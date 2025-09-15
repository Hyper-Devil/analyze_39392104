# main.py (Final architecture with delayed initialization)
import asyncio
import logging
import configparser
from datetime import datetime, timedelta
import os
import numpy as np
import uuid
from typing import Dict, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR, EVENT_JOB_MISSED

from database import DatabaseManager
from bilibili_client import BilibiliClient
from visualizer import create_and_save_visualizations
from prediction import PredictionManager

# --- All config loading remains the same --- 
config = configparser.ConfigParser()
config.read('config.ini')
LOG_FILE = config['paths']['log_file']
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
logging.basicConfig(
    level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.FileHandler(LOG_FILE, encoding='utf-8'), logging.StreamHandler()]
)

# --- Task scheduler manager ---
class TaskSchedulerManager:
    def __init__(self, scheduler, db_manager, bili_client, prediction_manager):
        self.scheduler = scheduler
        self.db_manager = db_manager
        self.bili_client = bili_client
        self.prediction_manager = prediction_manager
        self.task_stats = {}  # Track task execution stats
        self.active_jobs = {}  # Track active job IDs and their info
        self.scheduling_errors = []  # Track scheduling errors
        self.max_error_history = 50  # Keep last 50 errors
        
        # Add job listener to track job execution
        self.scheduler.add_listener(self._job_listener, 
                                   mask=(EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED))
        
    def schedule_check_videos_task(self, delay_minutes=None, task_start_time=None):
        """Schedule the next check videos task"""
        try:
            if task_start_time is None:
                task_start_time = datetime.now()
                
            if delay_minutes is not None:
                # Use specified delay
                next_interval = delay_minutes
                stage_info = "手动调度"
            else:
                # Calculate intelligent interval and stage info using sync methods
                try:
                    next_interval = self._calculate_check_interval()
                    stage_info = self._get_check_stage_info()
                except Exception as e:
                    logging.warning(f"计算智能调度间隔失败，使用默认值: {e}")
                    next_interval = int(config['SCHEDULING']['pre_update_check_interval_minutes'])
                    stage_info = "初始化调度"
            next_run_time = self._apply_sleep_mode(task_start_time + timedelta(minutes=next_interval))
            
            # Generate unique job id
            job_id = f"check_videos_{uuid.uuid4().hex[:8]}"
            
            self.scheduler.add_job(
                check_for_new_videos_impl,
                'date', 
                run_date=next_run_time, 
                id=job_id,
                args=[self.db_manager, self.bili_client, self]
            )
            
            # Register job for tracking
            self._register_job(job_id, 'check_videos', next_run_time)
            
            # Log scheduling info (stage_info already set above)
            freq_display = self._format_frequency(next_interval)
            logging.info(f"【检查更新】当前处于\"{stage_info}\"，频率: {freq_display}，已调度至: {next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id})")
            
        except Exception as e:
            logging.error(f"调度检查更新任务时发生错误: {e}", exc_info=True)
            # Fallback scheduling
            fallback_time = datetime.now() + timedelta(minutes=30)
            self.scheduler.add_job(
                check_for_new_videos_impl,
                'date',
                run_date=fallback_time,
                id=f"check_videos_fallback_{uuid.uuid4().hex[:8]}",
                args=[self.db_manager, self.bili_client, self]
            )
    
    def schedule_track_stats_task(self, delay_minutes=None, task_start_time=None):
        """Schedule the next track stats task"""
        try:
            if task_start_time is None:
                task_start_time = datetime.now()
            
            if delay_minutes is not None:
                # Use specified delay
                interval_minutes = delay_minutes
                current_stage_info = "手动调度"
            else:
                # Use default values for initial scheduling
                interval_minutes = int(config['TRACKING']['golden_period_interval_minutes'])
                current_stage_info = "初始化调度"
            
            next_run_time = task_start_time + timedelta(minutes=interval_minutes)
            
            # Generate unique job id
            job_id = f"track_stats_{uuid.uuid4().hex[:8]}"
            
            self.scheduler.add_job(
                track_current_video_stats_impl,
                'date',
                run_date=next_run_time,
                id=job_id,
                args=[self.db_manager, self.bili_client, self]
            )
            
            # Register job for tracking
            self._register_job(job_id, 'track_stats', next_run_time)
            
            # Log scheduling info
            freq_display = self._format_frequency(interval_minutes)
            logging.info(f"【数据追踪】{current_stage_info}，频率: {freq_display}，已调度至: {next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id})")
            
        except Exception as e:
            logging.error(f"调度数据追踪任务时发生错误: {e}", exc_info=True)
            # Fallback scheduling
            fallback_time = datetime.now() + timedelta(hours=1)
            job_id_fallback = f"track_stats_fallback_{uuid.uuid4().hex[:8]}"
            self.scheduler.add_job(
                track_current_video_stats_impl,
                'date',
                run_date=fallback_time,
                id=job_id_fallback,
                args=[self.db_manager, self.bili_client, self]
            )
            logging.info(f"使用备用调度: {fallback_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id_fallback})")
    
    def _calculate_check_interval(self):
        """Calculate the interval for check videos task (synchronous version)"""
        try:
            avg_cycle_days, std_dev_days = self.prediction_manager.get_prediction_data()
            
            # 简化版本：假设有最新视频，使用配置中的时间进行计算
            # 这是同步版本，无法查询数据库，但可以提供合理的默认值
            current_time = datetime.now()
            
            # 基于配置信息做粗略估算
            # 如果上次更新是平均周期前，应该处于安全期
            return int(config['SCHEDULING']['safe_period_check_interval_minutes'])
            
        except Exception as e:
            logging.warning(f"同步计算检查间隔失败: {e}")
            return int(config['SCHEDULING']['pre_update_check_interval_minutes'])
    
    def _get_check_stage_info(self):
        """Get current stage info for check videos task (synchronous version)"""
        try:
            # 同步版本无法查询数据库，返回合理的默认阶段
            return "安全期 (启动阶段)"
        except Exception as e:
            logging.warning(f"同步获取检查阶段信息失败: {e}")
            return "启动阶段"
    
    def _get_next_track_interval(self, publish_timestamp):
        """Calculate tracking interval based on video age"""
        hours_since_publish = (datetime.now().timestamp() - publish_timestamp) / 3600
        
        golden_hours = int(config['TRACKING']['golden_period_hours'])
        decay_duration = int(config['TRACKING']['decay_duration_hours'])
        total_decay_end_hours = golden_hours + decay_duration
        
        publish_time = datetime.fromtimestamp(publish_timestamp)
        
        if hours_since_publish < golden_hours:
            interval = int(config['TRACKING']['golden_period_interval_minutes'])
            decay_start_time = publish_time + timedelta(hours=golden_hours)
            stage_info = f"黄金期 (至{decay_start_time.strftime('%m-%d %H:%M')}进入衰减期)"
            return stage_info, interval
        elif hours_since_publish < total_decay_end_hours:
            progress = (hours_since_publish - golden_hours) / decay_duration
            min_interval = int(config['TRACKING']['golden_period_interval_minutes'])
            max_interval = int(config['TRACKING']['long_tail_interval_minutes'])
            interval = int(min_interval + (max_interval - min_interval) * progress)
            tail_start_time = publish_time + timedelta(hours=total_decay_end_hours)
            stage_info = f"衰减期 (至{tail_start_time.strftime('%m-%d %H:%M')}进入长尾期)"
            return stage_info, interval
        else:
            interval = int(config['TRACKING']['long_tail_interval_minutes'])
            tail_start_time = publish_time + timedelta(hours=total_decay_end_hours)
            stage_info = f"长尾期 (自{tail_start_time.strftime('%m-%d %H:%M')}开始)"
            return stage_info, interval
    
    def _apply_sleep_mode(self, next_run_time):
        """Apply sleep mode to next run time"""
        sleep_start = int(config['sleep_mode']['sleep_start_hour'])
        sleep_end = int(config['sleep_mode']['sleep_end_hour'])
        
        current_hour = next_run_time.hour
        if sleep_start <= sleep_end:
            if sleep_start <= current_hour < sleep_end:
                next_run_time = next_run_time.replace(hour=sleep_end, minute=0, second=0, microsecond=0)
                if next_run_time <= datetime.now():
                    next_run_time += timedelta(days=1)
        else:
            if current_hour >= sleep_start or current_hour < sleep_end:
                next_run_time = next_run_time.replace(hour=sleep_end, minute=0, second=0, microsecond=0)
                if next_run_time <= datetime.now():
                    next_run_time += timedelta(days=1)
        return next_run_time
    
    def _format_frequency(self, interval_minutes):
        """Format frequency display"""
        if interval_minutes >= 60:
            return f"{interval_minutes//60}小时{interval_minutes%60}分钟" if interval_minutes % 60 else f"{interval_minutes//60}小时"
        else:
            return f"{interval_minutes}分钟"
    
    def _job_listener(self, event):
        """Listen to job execution events for monitoring"""
        try:
            job_id = event.job_id
            
            if event.exception:
                # Job failed
                error_info = {
                    'timestamp': datetime.now(),
                    'job_id': job_id,
                    'error': str(event.exception),
                    'event_type': 'JOB_ERROR'
                }
                self.scheduling_errors.append(error_info)
                logging.error(f"任务执行失败: {job_id}, 错误: {event.exception}")
            elif hasattr(event, 'scheduled_run_time'):
                # Job was missed
                if event.code == EVENT_JOB_MISSED:
                    missed_info = {
                        'timestamp': datetime.now(),
                        'job_id': job_id,
                        'scheduled_time': event.scheduled_run_time,
                        'event_type': 'JOB_MISSED'
                    }
                    self.scheduling_errors.append(missed_info)
                    logging.warning(f"任务被错过: {job_id}, 计划时间: {event.scheduled_run_time}")
                    
                    # Try to reschedule missed task immediately
                    self._handle_missed_task(job_id, event.scheduled_run_time)
                else:
                    # Job executed successfully
                    logging.debug(f"任务执行成功: {job_id}")
            
            # Clean up old errors
            if len(self.scheduling_errors) > self.max_error_history:
                self.scheduling_errors = self.scheduling_errors[-self.max_error_history:]
                
            # Update active jobs tracking
            if job_id in self.active_jobs:
                if event.exception or event.code == EVENT_JOB_MISSED:
                    self.active_jobs[job_id]['status'] = 'failed'
                    self.active_jobs[job_id]['completed_at'] = datetime.now()
                else:
                    self.active_jobs[job_id]['status'] = 'completed'
                    self.active_jobs[job_id]['completed_at'] = datetime.now()
                    
        except Exception as e:
            logging.error(f"任务监听器错误: {e}", exc_info=True)
    
    def _handle_missed_task(self, job_id, scheduled_time):
        """Handle missed tasks by immediately rescheduling them"""
        try:
            # Determine task type from job_id
            if job_id.startswith('check_videos_'):
                # Reschedule check videos task with a short delay
                logging.info(f"重新调度被错过的检查更新任务: {job_id}")
                self.schedule_check_videos_task(delay_minutes=1)  # Reschedule in 1 minute
            elif job_id.startswith('track_stats_'):
                # Reschedule track stats task with a short delay
                logging.info(f"重新调度被错过的数据追踪任务: {job_id}")
                self.schedule_track_stats_task(delay_minutes=1)  # Reschedule in 1 minute
        except Exception as e:
            logging.error(f"重新调度被错过任务时发生错误: {e}", exc_info=True)
    
    def _register_job(self, job_id, job_type, scheduled_time):
        """Register a new job for tracking"""
        self.active_jobs[job_id] = {
            'type': job_type,
            'scheduled_at': scheduled_time,
            'created_at': datetime.now(),
            'status': 'scheduled'
        }
        
        # Clean up old completed jobs (keep last 10)
        completed_jobs = [(k, v) for k, v in self.active_jobs.items() 
                         if v.get('status') in ['completed', 'failed']]
        if len(completed_jobs) > 10:
            # Remove oldest completed jobs
            completed_jobs.sort(key=lambda x: x[1].get('completed_at', datetime.min))
            for job_id_to_remove, _ in completed_jobs[:-10]:
                del self.active_jobs[job_id_to_remove]
    
    def cancel_track_stats_jobs(self):
        """Cancel all active track stats jobs"""
        try:
            cancelled_count = 0
            # Get all scheduled jobs
            jobs = self.scheduler.get_jobs()
            for job in jobs:
                if job.id.startswith('track_stats_'):
                    self.scheduler.remove_job(job.id)
                    cancelled_count += 1
                    # Update tracking
                    if job.id in self.active_jobs:
                        self.active_jobs[job.id]['status'] = 'cancelled'
                        self.active_jobs[job.id]['completed_at'] = datetime.now()
            
            if cancelled_count > 0:
                logging.info(f"已取消 {cancelled_count} 个数据追踪任务")
        except Exception as e:
            logging.error(f"取消数据追踪任务时发生错误: {e}", exc_info=True)

    async def schedule_initial_tasks_with_accurate_status(self):
        """在数据库初始化完成后，创建具有准确状态信息的初始任务"""
        try:
            logging.info("正在创建具有准确状态的初始任务...")
            
            # 1. 创建检查更新任务
            check_interval, check_stage_info = await self.calculate_detailed_check_interval_and_stage()
            check_start_time = datetime.now()
            check_next_run_time = self._apply_sleep_mode(check_start_time + timedelta(minutes=check_interval))
            
            check_job_id = f"check_videos_{uuid.uuid4().hex[:8]}"
            self.scheduler.add_job(
                check_for_new_videos_impl,
                'date', 
                run_date=check_next_run_time, 
                id=check_job_id,
                args=[self.db_manager, self.bili_client, self]
            )
            
            self._register_job(check_job_id, 'check_videos', check_next_run_time)
            check_freq_display = self._format_frequency(check_interval)
            logging.info(f"【检查更新】当前处于\"{check_stage_info}\"，频率: {check_freq_display}，已调度至: {check_next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {check_job_id})")
            
            # 2. 创建数据追踪任务（为最新视频）- 启动时立即执行一次
            latest_video = await self.db_manager.get_latest_video()
            if latest_video:
                # 立即执行一次数据追踪任务
                logging.info("【数据追踪】启动时立即执行一次数据追踪任务")
                await track_video_stats_impl(self.db_manager, self.bili_client, self, latest_video['bvid'], reschedule_only=False)
                
                logging.info("【数据追踪】启动时的数据追踪任务执行完成，后续将按策略调度")
            else:
                logging.warning("没有找到最新视频，无法创建数据追踪任务")
            
            logging.info("初始任务已创建完成。")
            
        except Exception as e:
            logging.error(f"创建具有准确状态的初始任务时发生错误: {e}", exc_info=True)

    def get_scheduler_status(self):
        """Get current scheduler status for monitoring"""
        active_jobs = [job for job in self.active_jobs.values() if job['status'] == 'scheduled']
        recent_errors = [err for err in self.scheduling_errors 
                        if (datetime.now() - err['timestamp']).total_seconds() < 3600]  # Last hour
        
        return {
            'active_jobs_count': len(active_jobs),
            'total_jobs_tracked': len(self.active_jobs),
            'recent_errors_count': len(recent_errors),
            'last_error': self.scheduling_errors[-1] if self.scheduling_errors else None,
            'scheduler_running': self.scheduler.running
        }
    
    async def calculate_detailed_check_interval_and_stage(self):
        """Calculate detailed interval and stage info for check videos task"""
        try:
            avg_cycle_days, std_dev_days = self.prediction_manager.get_prediction_data()
            
            # Get latest video info asynchronously
            latest_video = await self.db_manager.get_latest_video()
            
            if latest_video:
                last_video_time = datetime.fromtimestamp(latest_video['pub_timestamp'])
                high_freq_start_time = last_video_time + timedelta(days=avg_cycle_days - std_dev_days)
                expected_update_time = last_video_time + timedelta(days=avg_cycle_days)
                current_time = datetime.now()
                
                if current_time < high_freq_start_time:
                    interval = int(config['SCHEDULING']['safe_period_check_interval_minutes'])
                    stage_info = f"安全期 (至{high_freq_start_time.strftime('%m-%d %H:%M')}进入衰减逼近期)"
                    return interval, stage_info
                elif current_time < expected_update_time:
                    total_duration = (expected_update_time - high_freq_start_time).total_seconds() / 3600
                    elapsed = (current_time - high_freq_start_time).total_seconds() / 3600
                    progress = elapsed / total_duration if total_duration > 0 else 0
                    max_freq = int(config['SCHEDULING']['pre_update_check_interval_minutes'])
                    min_freq = int(config['SCHEDULING']['safe_period_check_interval_minutes'])
                    interval = int(min_freq - (min_freq - max_freq) * progress)
                    stage_info = f"衰减逼近期 (自{high_freq_start_time.strftime('%m-%d %H:%M')}开始，至{expected_update_time.strftime('%m-%d %H:%M')}进入高频蹲点期)"
                    return interval, stage_info
                else:
                    interval = int(config['SCHEDULING']['pre_update_check_interval_minutes'])
                    hours_overdue = (current_time - expected_update_time).total_seconds() / 3600
                    if hours_overdue <= 24:
                        stage_info = f"高频蹲点期 (自{expected_update_time.strftime('%m-%d %H:%M')}开始)"
                    else:
                        stage_info = f"超期阶段 (已超过预期更新时间{expected_update_time.strftime('%m-%d %H:%M')})"
                    return interval, stage_info
            else:
                interval = int(config['SCHEDULING']['pre_update_check_interval_minutes'])
                return interval, "初始化"
        except Exception as e:
            logging.error(f"计算详细检查间隔时发生错误: {e}", exc_info=True)
            interval = int(config['SCHEDULING']['pre_update_check_interval_minutes'])
            return interval, "错误恢复"
    
    async def calculate_detailed_track_interval_and_stage(self, task_start_time):
        """Calculate detailed interval and stage info for track stats task"""
        try:
            # Get latest video info asynchronously
            latest_video = await self.db_manager.get_latest_video()
            
            if latest_video:
                publish_timestamp = latest_video['pub_timestamp']
                hours_since_publish = (task_start_time.timestamp() - publish_timestamp) / 3600
                
                golden_hours = int(config['TRACKING']['golden_period_hours'])
                decay_duration = int(config['TRACKING']['decay_duration_hours'])
                total_decay_end_hours = golden_hours + decay_duration
                
                publish_time = datetime.fromtimestamp(publish_timestamp)
                
                if hours_since_publish < golden_hours:
                    interval = int(config['TRACKING']['golden_period_interval_minutes'])
                    decay_start_time = publish_time + timedelta(hours=golden_hours)
                    stage_info = f"黄金期 (至{decay_start_time.strftime('%m-%d %H:%M')}进入衰减期)"
                elif hours_since_publish < total_decay_end_hours:
                    progress = (hours_since_publish - golden_hours) / decay_duration
                    min_interval = int(config['TRACKING']['golden_period_interval_minutes'])
                    max_interval = int(config['TRACKING']['long_tail_interval_minutes'])
                    interval = int(min_interval + (max_interval - min_interval) * progress)
                    tail_start_time = publish_time + timedelta(hours=total_decay_end_hours)
                    stage_info = f"衰减期 (至{tail_start_time.strftime('%m-%d %H:%M')}进入长尾期)"
                else:
                    interval = int(config['TRACKING']['long_tail_interval_minutes'])
                    tail_start_time = publish_time + timedelta(hours=total_decay_end_hours)
                    stage_info = f"长尾期 (自{tail_start_time.strftime('%m-%d %H:%M')}开始)"
                
                # Calculate next run time with sleep mode consideration
                next_run_time = self._apply_sleep_mode(task_start_time + timedelta(minutes=interval))
                
                return interval, stage_info, next_run_time
            else:
                # No latest video found, use default values
                interval = int(config['TRACKING']['golden_period_interval_minutes'])
                next_run_time = self._apply_sleep_mode(task_start_time + timedelta(minutes=interval))
                return interval, "无视频数据", next_run_time
                
        except Exception as e:
            logging.error(f"计算详细追踪间隔时发生错误: {e}", exc_info=True)
            # Fallback to safe defaults
            interval = 60  # 1 hour
            next_run_time = self._apply_sleep_mode(task_start_time + timedelta(minutes=interval))
            return interval, "错误恢复", next_run_time

# --- Refactored task functions ---

async def check_for_new_videos_impl(db_manager, bili_client, task_scheduler):
    """检查新视频任务实现 - 只检查基础信息，不请求详细统计"""
    task_start_time = datetime.now()
    
    try:
        logging.info("正在检查新视频...")
        
        # 1. 获取网站最新1个视频的基础信息
        web_videos = await bili_client.get_latest_videos(ps=1)
        if not web_videos:
            logging.warning("无法获取网站最新视频")
            return
        
        latest_web_video = web_videos[0]
        
        # 2. 获取数据库中的最新视频
        latest_db_video = await db_manager.get_latest_video()
        
        # 3. 检查是否有更新
        is_new_video_found = False
        
        if not latest_db_video:
            # 数据库为空，当前网站视频肯定是新的
            is_new_video_found = True
        elif latest_web_video['bvid'] != latest_db_video['bvid']:
            # 网站最新视频和数据库最新视频不同，发现新视频
            is_new_video_found = True
        elif latest_db_video['is_processed'] == 0:
            # 最新视频已经在数据库中但未被完整处理过，需要重新处理
            is_new_video_found = True
            logging.info(f"检测到已添加但未完整处理的视频: {latest_db_video['title']}")
        
        if is_new_video_found:
            # 发现更新！
            logging.info(f"🎉 检测到新视频: {latest_web_video['title']}")
            
            # 4. 检查是否有多个更新
            update_count = 0
            new_videos = []
            
            # 从网站获取更多视频来检测多个更新
            more_videos = await bili_client.get_latest_videos(ps=10)  # 获取更多视频用于检测
            
            for video in more_videos:
                # 检查这个视频是否在数据库中
                if not await db_manager.video_exists(video['bvid']):
                    update_count += 1
                    new_videos.append({
                        'bvid': video['bvid'],
                        'aid': video['aid'],
                        'title': video['title'],
                        'series_title': BilibiliClient.extract_series_title(video['title']),
                        'pub_timestamp': video['created']
                    })
                else:
                    # 遇到已存在的视频，停止检查
                    break
            
            # 5. 处理更新
            if update_count > 1:
                logging.error(f"❗ 检测到 {update_count} 个更新，这是异常情况！")
                logging.error(f"多个更新的视频: {[v['title'] for v in new_videos]}")
                logging.info("只处理最新的视频")
            
            # 6. 添加新视频到数据库（如果有的话）
            if new_videos:
                new_videos.sort(key=lambda x: x['pub_timestamp'], reverse=True)
                await db_manager.add_videos_batch(new_videos)
                latest_video_bvid = new_videos[0]['bvid']  # 最新视频的BVID
            else:
                # 没有新视频需要添加，使用当前数据库中的最新视频
                if latest_db_video:
                    latest_video_bvid = latest_db_video['bvid']
                else:
                    logging.error("无法获取最新视频BVID，跳过后续处理")
                    return
            
            # 7. 为上一个视频生成可视化报告
            await analyze_and_visualize_previous_video(db_manager)
            
            # 8. 重新计算预测周期 - 从API获取最新数据重新预测
            await update_prediction_data_and_config(db_manager, bili_client, task_scheduler.prediction_manager)
            
            # 9. 终止旧的数据追踪任务
            task_scheduler.cancel_track_stats_jobs()
            
            # 10. 为最新视频创建新的数据追踪任务（指定BVID）
            await schedule_track_stats_for_video(task_scheduler, latest_video_bvid, immediate=True)
            
            # 11. 标记最新视频为已处理（完成新视频发现流程）
            await db_manager.mark_video_as_processed(latest_video_bvid)
            
        else:
            logging.info("未发现新视频更新")

    except Exception as e:
        logging.error(f"检查新视频时发生错误: {e}", exc_info=True)
    
    finally:
        # 调度下一次检查
        try:
            next_interval, stage_info = await task_scheduler.calculate_detailed_check_interval_and_stage()
            next_run_time = task_scheduler._apply_sleep_mode(task_start_time + timedelta(minutes=next_interval))
            
            job_id = f"check_videos_{uuid.uuid4().hex[:8]}"
            task_scheduler.scheduler.add_job(
                check_for_new_videos_impl,
                'date', 
                run_date=next_run_time, 
                id=job_id,
                args=[task_scheduler.db_manager, task_scheduler.bili_client, task_scheduler]
            )
            
            task_scheduler._register_job(job_id, 'check_videos', next_run_time)
            freq_display = task_scheduler._format_frequency(next_interval)
            logging.info(f"【检查更新】当前处于\"{stage_info}\",频率: {freq_display}，已调度至: {next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id})")
            
        except Exception as e:
            logging.error(f"调度下一次检查更新时发生错误: {e}", exc_info=True)
            task_scheduler.schedule_check_videos_task(delay_minutes=30, task_start_time=task_start_time)

async def schedule_track_stats_for_video(task_scheduler, target_bvid, immediate=False):
    """为指定视频创建数据追踪任务"""
    try:
        if immediate:
            # 立即执行一次
            await track_video_stats_impl(task_scheduler.db_manager, task_scheduler.bili_client, task_scheduler, target_bvid, reschedule_only=False)
        else:
            # 直接调度
            interval_minutes, current_stage_info, next_run_time = await task_scheduler.calculate_detailed_track_interval_and_stage(datetime.now())
            
            job_id = f"track_stats_{uuid.uuid4().hex[:8]}"
            task_scheduler.scheduler.add_job(
                track_video_stats_impl,
                'date',
                run_date=next_run_time,
                id=job_id,
                args=[task_scheduler.db_manager, task_scheduler.bili_client, task_scheduler, target_bvid, False]  # reschedule_only=False
            )
            
            task_scheduler._register_job(job_id, 'track_stats', next_run_time)
            freq_display = task_scheduler._format_frequency(interval_minutes)
            logging.info(f"【数据追踪】当前处于\"{current_stage_info}\",频率: {freq_display}，已调度至: {next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id})")
    
    except Exception as e:
        logging.error(f"创建数据追踪任务时发生错误: {e}", exc_info=True)

async def track_video_stats_impl(db_manager, bili_client, task_scheduler, target_bvid, reschedule_only=True):
    """数据追踪任务实现 - 专注于追踪指定视频"""
    task_start_time = datetime.now()
    
    try:
        if not reschedule_only:
            # 执行数据采集
            logging.info(f"正在追踪视频 {target_bvid} 的数据...")
            
            # 获取视频详细统计数据
            video_stats = await bili_client.get_video_stats(target_bvid)
            if video_stats:
                logging.info(f"视频统计数据: 播放量 {video_stats.get('view', 0):,}, 点赞 {video_stats.get('like', 0):,}, 投币 {video_stats.get('coin', 0):,}")
            else:
                logging.warning(f"获取视频 {target_bvid} 的统计数据失败")
                video_stats = {}
            
            # 获取用户粉丝数
            user_info = await bili_client.get_user_info()
            follower_count = 0
            if user_info and user_info.get('follower_count') is not None:
                follower_count = user_info.get('follower_count', 0)
                logging.info(f"当前粉丝数: {follower_count:,}")
            else:
                logging.warning("获取用户粉丝数失败")
            
            # 记录到数据库
            await db_manager.log_stats(target_bvid, video_stats, follower_count)
    
    except Exception as e:
        logging.error(f"追踪视频数据时发生错误: {e}", exc_info=True)
    
    finally:
        # 调度下一次执行
        try:
            interval_minutes, current_stage_info, next_run_time = await task_scheduler.calculate_detailed_track_interval_and_stage(task_start_time)
            
            job_id = f"track_stats_{uuid.uuid4().hex[:8]}"
            task_scheduler.scheduler.add_job(
                track_video_stats_impl,
                'date',
                run_date=next_run_time,
                id=job_id,
                args=[task_scheduler.db_manager, task_scheduler.bili_client, task_scheduler, target_bvid, False]  # reschedule_only=False to execute data collection
            )
            
            task_scheduler._register_job(job_id, 'track_stats', next_run_time)
            freq_display = task_scheduler._format_frequency(interval_minutes)
            logging.info(f"【数据追踪】当前处于\"{current_stage_info}\",频率: {freq_display}，已调度至: {next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id})")
            
        except Exception as e:
            logging.error(f"调度下一次数据追踪时发生错误: {e}", exc_info=True)
            task_scheduler.schedule_track_stats_task(delay_minutes=60, task_start_time=task_start_time)

# Legacy function - kept for backward compatibility but should not be used in new logic
async def track_current_video_stats_impl(db_manager, bili_client, task_scheduler, reschedule_only=True):
    """实际的数据追踪任务实现，不包含调度逻辑"""
    task_start_time = datetime.now()
    
    try:
        latest_video = await db_manager.get_latest_video()
        if not latest_video: 
            logging.warning("没有找到最新视频，跳过数据追踪")
            return
            
        if not reschedule_only:
            # 实际执行数据采集
            logging.info(f"正在追踪视频 {latest_video['title']} 的数据...")
            
            # 获取视频统计数据
            video_stats = await bili_client.get_video_stats(latest_video['bvid'])
            if video_stats:
                logging.info(f"视频统计数据: 播放量 {video_stats.get('view', 0):,}, 点赞 {video_stats.get('like', 0):,}, 投币 {video_stats.get('coin', 0):,}")
            else:
                logging.warning(f"获取视频 {latest_video['bvid']} 的统计数据失败")
                video_stats = {}
            
            # 获取用户粉丝数
            user_info = await bili_client.get_user_info()
            follower_count = 0
            if user_info and user_info.get('follower_count') is not None:
                follower_count = user_info.get('follower_count', 0)
                logging.info(f"当前粉丝数: {follower_count:,}")
            else:
                logging.warning("获取用户粉丝数失败")
                follower_count = 0
            
            # 记录到数据库
            await db_manager.log_stats(latest_video['bvid'], video_stats, follower_count)
            
    except Exception as e:
        logging.error(f"追踪视频数据时发生错误: {e}", exc_info=True)
    
    finally:
        # 在finally块中调度下一次执行，使用异步计算
        try:
            interval_minutes, current_stage_info, next_run_time = await task_scheduler.calculate_detailed_track_interval_and_stage(task_start_time)
            
            # Generate unique job id
            job_id = f"track_stats_{uuid.uuid4().hex[:8]}"
            
            task_scheduler.scheduler.add_job(
                track_current_video_stats_impl,
                'date',
                run_date=next_run_time,
                id=job_id,
                args=[task_scheduler.db_manager, task_scheduler.bili_client, task_scheduler]
            )
            
            # Register job for tracking
            task_scheduler._register_job(job_id, 'track_stats', next_run_time)
            
            # Log detailed scheduling info
            freq_display = task_scheduler._format_frequency(interval_minutes)
            logging.info(f"【数据追踪】当前处于\"{current_stage_info}\",频率: {freq_display}，已调度至: {next_run_time.strftime('%Y-%m-%d %H:%M')} (ID: {job_id})")
            
        except Exception as e:
            logging.error(f"调度下一次数据追踪时发生错误: {e}", exc_info=True)
            # Fallback
            task_scheduler.schedule_track_stats_task(delay_minutes=60, task_start_time=task_start_time)

async def analyze_and_visualize_previous_video(db_manager):
    """分析和可视化上一个视频的数据"""
    unprocessed_video = await db_manager.get_unprocessed_video()
    if unprocessed_video:
        logging.info(f"开始为视频 {unprocessed_video['title']} 生成可视化报告...")
        stats = await db_manager.get_stats_for_video(unprocessed_video['bvid'])
        if stats:
            output_dir = config['paths']['output_dir']
            create_and_save_visualizations(unprocessed_video, stats, output_dir)
            await db_manager.mark_video_as_processed(unprocessed_video['bvid'])
            logging.info(f"视频 {unprocessed_video['title']} 的报告已生成完成。")

async def initialize_video_database(db_manager, bili_client, prediction_manager):
    """智能初始化视频数据库，确保有足够的视频用于预测"""
    logging.info("开始智能初始化视频数据库...")
    try:
        lookback_count = int(config['settings']['lookback_videos_for_prediction'])
        
        # 检查数据库是否有视频数据
        has_videos = await db_manager.has_videos()
        
        if not has_videos:
            # 情况A: 数据库为空，直接请求lookback_count个视频
            logging.info("数据库为空，正在获取初始视频数据...")
            latest_videos = await bili_client.get_latest_videos(ps=lookback_count)
            
            if not latest_videos or len(latest_videos) < 2:
                logging.warning("获取的视频数量不足，无法进行有效预测。")
                return False
            
            # 批量添加到数据库
            videos_to_add = []
            for video in latest_videos:
                videos_to_add.append({
                    'bvid': video['bvid'],
                    'aid': video['aid'],
                    'title': video['title'],
                    'series_title': BilibiliClient.extract_series_title(video['title']),
                    'pub_timestamp': video['created']
                })
            
            await db_manager.add_videos_batch(videos_to_add)
            logging.info(f"已添加 {len(videos_to_add)} 个视频到数据库")
            
        else:
            # 情况B: 数据库有视频，智能补齐到lookback_count个
            logging.info("数据库已有视频数据，正在检查是否需要补齐...")
            current_count = await db_manager.get_video_count()
            latest_video_in_db = await db_manager.get_latest_video()
            
            if current_count >= lookback_count:
                logging.info(f"数据库已有 {current_count} 个视频，无需补齐")
            else:
                # 需要补齐视频
                need_count = lookback_count - current_count
                logging.info(f"需要补齐 {need_count} 个视频")
                
                # 请求更多视频，从网站获取
                web_videos = await bili_client.get_latest_videos(ps=lookback_count)
                
                if web_videos:
                    # 逐个检查并添加新视频
                    videos_to_add = []
                    for video in web_videos:
                        if not await db_manager.video_exists(video['bvid']):
                            videos_to_add.append({
                                'bvid': video['bvid'],
                                'aid': video['aid'],
                                'title': video['title'],
                                'series_title': BilibiliClient.extract_series_title(video['title']),
                                'pub_timestamp': video['created']
                            })
                    
                    if videos_to_add:
                        await db_manager.add_videos_batch(videos_to_add)
                        logging.info(f"补齐了 {len(videos_to_add)} 个新视频")
                    else:
                        logging.info("所有网站视频均已在数据库中")
        
        # 更新预测数据 - 从API获取最新数据重新预测
        await update_prediction_data_and_config(db_manager, bili_client, prediction_manager)
        return True
        
    except Exception as e:
        logging.error(f"初始化视频数据库时发生错误: {e}", exc_info=True)
        return False

async def update_prediction_data_from_database(db_manager, prediction_manager):
    """从数据库中的视频数据计算并更新预测周期"""
    try:
        # 获取数据库中的最新视频用于预测
        lookback_count = int(config['settings']['lookback_videos_for_prediction'])
        latest_videos_in_db = await db_manager.get_latest_videos_count(lookback_count)
        
        if len(latest_videos_in_db) < 2:
            logging.warning("数据库中视频数量不足，无法进行有效预测")
            return
        
        # 更新预测表
        prediction_videos = []
        for video in latest_videos_in_db:
            prediction_videos.append({
                'bvid': video['bvid'],
                'created': video['pub_timestamp']
            })
        
        await db_manager.replace_videos_for_prediction(prediction_videos)
        logging.info(f"已将数据库中的 {len(prediction_videos)} 个视频更新到预测表")
        
        # 从数据库获取时间戳并计算周期
        timestamps = await db_manager.get_videos_for_prediction()
        avg_days, std_days = prediction_manager.calculate_update_cycle(timestamps)
        logging.info(f"计算出的新预测周期：平均 {avg_days:.2f} 天, 标准差 {std_days:.2f} 天。")
        
        # 更新到配置文件
        prediction_manager.update_prediction_in_config(avg_days, std_days)
        config.read('config.ini')
        logging.info("配置文件中的预测数据已成功更新。")
        
    except Exception as e:
        logging.error(f"更新预测数据时发生错误: {e}", exc_info=True)

async def update_prediction_data_and_config(db_manager, bili_client, prediction_manager):
    logging.info("开始更新预测数据和配置文件...")
    try:
        # 1. 从B站获取最新视频列表
        lookback_count = int(config['settings']['lookback_videos_for_prediction'])
        latest_videos = await bili_client.get_latest_videos(ps=lookback_count)
        if not latest_videos or len(latest_videos) < 2:
            logging.warning("获取的视频数量不足，无法进行有效预测。")
            return

        # 2. 更新数据库中的用于预测的视频列表
        await db_manager.replace_videos_for_prediction(latest_videos)
        logging.info(f"已将 {len(latest_videos)} 个最新视频信息存储到数据库用于预测。")

        # 3. 从数据库获取时间戳
        timestamps = await db_manager.get_videos_for_prediction()

        # 4. 计算新的周期和标准差
        avg_days, std_days = prediction_manager.calculate_update_cycle(timestamps)
        logging.info(f"计算出的新预测周期：平均 {avg_days:.2f} 天, 标准差 {std_days:.2f} 天。")

        # 5. 更新到内存缓存
        prediction_manager.update_prediction_cache(avg_days, std_days)
        logging.info("预测数据已成功更新到内存缓存。")

    except Exception as e:
        logging.error(f"更新预测数据时发生错误: {e}", exc_info=True)

# --- Main entry point where all objects are created ---
async def main():
    logging.info("--- B站数据分析脚本启动 ---")
    
    # 1. Create all objects inside the running loop
    db_manager = DatabaseManager(config['paths']['database_file'])
    bili_client = BilibiliClient(config['bilibili']['uid'])
    prediction_manager = PredictionManager()
    # Configure scheduler to handle missed jobs more gracefully
    job_defaults = {
        'coalesce': True,  # Combine multiple pending instances of same job
        'max_instances': 1,  # Only one instance of each job can run at a time
        'misfire_grace_time': 30  # Allow 30 seconds grace time for missed jobs
    }
    scheduler = AsyncIOScheduler(job_defaults=job_defaults)
    
    # 2. Create task scheduler manager
    task_scheduler = TaskSchedulerManager(scheduler, db_manager, bili_client, prediction_manager)

    await db_manager.initialize()
    writer_task = asyncio.create_task(db_manager.writer_loop())

    # Smart initialization of video database
    init_success = await initialize_video_database(db_manager, bili_client, prediction_manager)
    if not init_success:
        logging.error("视频数据库初始化失败，程序退出")
        return

    # 3. Start the scheduler first
    scheduler.start()
    logging.info("调度器已启动。")
    
    # Log initial scheduler status
    status = task_scheduler.get_scheduler_status()
    logging.info(f"调度器初始状态: 活跃任务={status['active_jobs_count']}, 运行状态={status['scheduler_running']}")
    
    # 4. Schedule initial tasks with accurate status information
    logging.info("正在创建具有准确状态的初始任务...")
    await task_scheduler.schedule_initial_tasks_with_accurate_status()
    
    logging.info("初始任务已调度。按 Ctrl+C 退出。")

    try:
        # Create a periodic status report task
        async def periodic_status_report():
            while True:
                await asyncio.sleep(1800)  # Every 30 minutes
                status = task_scheduler.get_scheduler_status()
                logging.info(f"调度器状态报告: 活跃任务={status['active_jobs_count']}, 近期错误={status['recent_errors_count']}, 总跟踪任务={status['total_jobs_tracked']}")
        
        status_task = asyncio.create_task(periodic_status_report())
        await writer_task
    except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
        logging.info("收到退出信号，正在关闭...")
        
        # Final status report
        final_status = task_scheduler.get_scheduler_status()
        logging.info(f"最终状态: 活跃任务={final_status['active_jobs_count']}, 总错误={len(task_scheduler.scheduling_errors)}")
        
        scheduler.shutdown(wait=False)
        await db_manager.write_queue.join()
        writer_task.cancel()
        try:
            status_task.cancel()
        except:
            pass
        db_manager.close()
        logging.info("--- 脚本已优雅地关闭 ---")

# Legacy wrapper functions for backward compatibility (if needed)
def apply_sleep_mode(next_run_time):
    """传统的休眠模式函数，保留以防其他代码依赖"""
    # This is now handled in TaskSchedulerManager._apply_sleep_mode
    sleep_start = int(config['sleep_mode']['sleep_start_hour'])
    sleep_end = int(config['sleep_mode']['sleep_end_hour'])
    
    current_hour = next_run_time.hour
    if sleep_start <= sleep_end:
        if sleep_start <= current_hour < sleep_end:
            next_run_time = next_run_time.replace(hour=sleep_end, minute=0, second=0, microsecond=0)
            if next_run_time <= datetime.now():
                next_run_time += timedelta(days=1)
    else:
        if current_hour >= sleep_start or current_hour < sleep_end:
            next_run_time = next_run_time.replace(hour=sleep_end, minute=0, second=0, microsecond=0)
            if next_run_time <= datetime.now():
                next_run_time += timedelta(days=1)
    return next_run_time

def get_next_track_interval(publish_timestamp):
    """传统的间隔计算函数，保留以防其他代码依赖"""
    # This is now handled in TaskSchedulerManager._get_next_track_interval
    hours_since_publish = (datetime.now().timestamp() - publish_timestamp) / 3600
    
    golden_hours = int(config['TRACKING']['golden_period_hours'])
    decay_duration = int(config['TRACKING']['decay_duration_hours'])
    total_decay_end_hours = golden_hours + decay_duration
    
    publish_time = datetime.fromtimestamp(publish_timestamp)
    
    if hours_since_publish < golden_hours:
        interval = int(config['TRACKING']['golden_period_interval_minutes'])
        decay_start_time = publish_time + timedelta(hours=golden_hours)
        stage_info = f"黄金期 (至{decay_start_time.strftime('%m-%d %H:%M')}进入衰减期)"
        return stage_info, interval
    elif hours_since_publish < total_decay_end_hours:
        progress = (hours_since_publish - golden_hours) / decay_duration
        min_interval = int(config['TRACKING']['golden_period_interval_minutes'])
        max_interval = int(config['TRACKING']['long_tail_interval_minutes'])
        interval = int(min_interval + (max_interval - min_interval) * progress)
        tail_start_time = publish_time + timedelta(hours=total_decay_end_hours)
        stage_info = f"衰减期 (至{tail_start_time.strftime('%m-%d %H:%M')}进入长尾期)"
        return stage_info, interval
    else:
        interval = int(config['TRACKING']['long_tail_interval_minutes'])
        tail_start_time = publish_time + timedelta(hours=total_decay_end_hours)
        stage_info = f"长尾期 (自{tail_start_time.strftime('%m-%d %H:%M')}开始)"
        return stage_info, interval

if __name__ == "__main__":
    try: 
        asyncio.run(main())
    except Exception as e: 
        logging.critical(f"程序发生致命错误: {e}", exc_info=True)
