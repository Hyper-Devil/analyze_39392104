#!/usr/bin/env python3
"""
手动导出视频数据分析报告的脚本

使用方式:
python export_current_video.py                    # 导出最新视频
python export_current_video.py --bvid BV1234567   # 导出指定视频
python export_current_video.py --debug            # 显示详细调试信息
python export_current_video.py --list             # 列出所有可导出的视频
"""

import asyncio
import argparse
import sys
import os
import configparser
import logging
from datetime import datetime

# 导入现有模块
from database import DatabaseManager
from visualizer import create_and_save_visualizations

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# 加载配置
config = configparser.ConfigParser()
config.read('config.ini')

async def get_all_videos_with_stats(db_manager):
    """获取所有有统计数据的视频列表"""
    async with db_manager.lock:
        cursor = db_manager.conn.cursor()
        query = """
        SELECT DISTINCT v.bvid, v.title, v.pub_timestamp, v.is_processed,
               COUNT(vs.log_id) as stats_count,
               MIN(vs.timestamp) as first_stat,
               MAX(vs.timestamp) as last_stat
        FROM videos v 
        LEFT JOIN stats_log vs ON v.bvid = vs.bvid 
        GROUP BY v.bvid, v.title, v.pub_timestamp, v.is_processed
        HAVING stats_count > 0
        ORDER BY v.pub_timestamp DESC
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [dict(zip(columns, row)) for row in rows]

async def get_video_stats_summary(db_manager, bvid):
    """获取视频统计数据的摘要信息"""
    async with db_manager.lock:
        cursor = db_manager.conn.cursor()
        query = """
        SELECT 
            COUNT(*) as total_records,
            MIN(view) as min_view, MAX(view) as max_view,
            MIN(like_count) as min_like, MAX(like_count) as max_like,
            MIN(coin) as min_coin, MAX(coin) as max_coin,
            MIN(favorite) as min_favorite, MAX(favorite) as max_favorite,
            MIN(danmaku) as min_danmaku, MAX(danmaku) as max_danmaku,
            MIN(follower_count) as min_followers, MAX(follower_count) as max_followers,
            MIN(timestamp) as first_timestamp, MAX(timestamp) as last_timestamp
        FROM stats_log 
        WHERE bvid = ?
        """
        cursor.execute(query, (bvid,))
        row = cursor.fetchone()
        if row:
            columns = [desc[0] for desc in cursor.description]
            return dict(zip(columns, row))
        return None

async def list_available_videos(db_manager):
    """列出所有可导出的视频"""
    videos = await get_all_videos_with_stats(db_manager)
    
    if not videos:
        print("❌ 数据库中没有找到任何有统计数据的视频")
        return
    
    print(f"\n📊 找到 {len(videos)} 个有数据的视频:\n")
    print(f"{'序号':<4} {'BV号':<15} {'统计数据点':<10} {'状态':<8} {'标题'}")
    print("-" * 80)
    
    for i, video in enumerate(videos, 1):
        status = "已处理" if video['is_processed'] else "未处理"
        title = video['title'][:40] + "..." if len(video['title']) > 40 else video['title']
        print(f"{i:<4} {video['bvid']:<15} {video['stats_count']:<10} {status:<8} {title}")
    
    print(f"\n💡 使用 --bvid 参数导出特定视频，例如: python export_current_video.py --bvid {videos[0]['bvid']}")

async def export_video_data(db_manager, bvid=None, debug=False):
    """导出指定视频的数据分析报告"""
    
    # 如果没有指定bvid，获取最新的视频
    if not bvid:
        latest_video = await db_manager.get_latest_video()
        if not latest_video:
            print("❌ 数据库中没有找到任何视频数据")
            return False
        bvid = latest_video['bvid']
        print(f"🎯 自动选择最新视频: {latest_video['title']} ({bvid})")
    
    # 获取视频信息
    async with db_manager.lock:
        cursor = db_manager.conn.cursor()
        cursor.execute("SELECT * FROM videos WHERE bvid = ?", (bvid,))
        row = cursor.fetchone()
        if not row:
            print(f"❌ 未找到BV号为 {bvid} 的视频")
            return False
        columns = [desc[0] for desc in cursor.description]
        video_info = dict(zip(columns, row))
    
    print(f"📹 视频信息: {video_info['title']}")
    pub_time = datetime.fromtimestamp(video_info['pub_timestamp'])
    print(f"📅 发布时间: {pub_time.strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 获取统计数据
    stats = await db_manager.get_stats_for_video(bvid)
    if not stats:
        print(f"❌ 未找到BV号为 {bvid} 的统计数据")
        return False
    
    # 获取数据摘要
    summary = await get_video_stats_summary(db_manager, bvid)
    if summary:
        print(f"\n📈 数据摘要:")
        print(f"   总记录数: {summary['total_records']}")
        
        first_time = datetime.fromtimestamp(summary['first_timestamp'])
        last_time = datetime.fromtimestamp(summary['last_timestamp'])
        duration = last_time - first_time
        print(f"   数据时间范围: {first_time.strftime('%m-%d %H:%M')} ~ {last_time.strftime('%m-%d %H:%M')} (持续 {duration})")
        
        print(f"   播放量范围: {summary['min_view']:,} ~ {summary['max_view']:,}")
        print(f"   点赞数范围: {summary['min_like']:,} ~ {summary['max_like']:,}")
        print(f"   投币数范围: {summary['min_coin']:,} ~ {summary['max_coin']:,}")
        print(f"   收藏数范围: {summary['min_favorite']:,} ~ {summary['max_favorite']:,}")
        print(f"   粉丝数范围: {summary['min_followers']:,} ~ {summary['max_followers']:,}")
        
        # 数据有效性检查
        has_growth = (summary['max_view'] > summary['min_view'] or 
                     summary['max_like'] > summary['min_like'] or 
                     summary['max_coin'] > summary['min_coin'] or 
                     summary['max_favorite'] > summary['min_favorite'])
        
        if not has_growth:
            print(f"\n⚠️  警告: 所有数据指标都没有变化，可能存在数据收集问题")
        
        if summary['total_records'] < 5:
            print(f"\n⚠️  警告: 数据点较少 ({summary['total_records']} 个)，图表可能不够完整")
    
    # 调试模式显示原始数据样本
    if debug:
        total_records = len(stats)
        if total_records <= 10:
            # 如果总数据少于等于10条，显示全部
            print(f"\n🔍 调试信息 - 数据样本 (全部 {total_records} 条):")
            for i, stat in enumerate(stats):
                timestamp = datetime.fromtimestamp(stat['timestamp'])
                print(f"   [{i+1}] {timestamp.strftime('%m-%d %H:%M')} | "
                      f"播放:{stat['view']:,} 赞:{stat['like_count']:,} "
                      f"币:{stat['coin']:,} 藏:{stat['favorite']:,} 粉:{stat['follower_count']:,}")
        else:
            # 显示前后各5条
            print(f"\n🔍 调试信息 - 数据样本 (前5条 + 后5条，共 {total_records} 条):")
            
            # 显示前5条
            print("   📍 最早的5条数据:")
            for i, stat in enumerate(stats[:5]):
                timestamp = datetime.fromtimestamp(stat['timestamp'])
                print(f"   [{i+1}] {timestamp.strftime('%m-%d %H:%M')} | "
                      f"播放:{stat['view']:,} 赞:{stat['like_count']:,} "
                      f"币:{stat['coin']:,} 藏:{stat['favorite']:,} 粉:{stat['follower_count']:,}")
            
            # 显示省略信息
            omitted_count = total_records - 10
            if omitted_count > 0:
                print(f"   ... (省略中间 {omitted_count} 条数据) ...")
            
            # 显示后5条
            print("   📍 最新的5条数据:")
            for i, stat in enumerate(stats[-5:], start=total_records-4):
                timestamp = datetime.fromtimestamp(stat['timestamp'])
                print(f"   [{i}] {timestamp.strftime('%m-%d %H:%M')} | "
                      f"播放:{stat['view']:,} 赞:{stat['like_count']:,} "
                      f"币:{stat['coin']:,} 藏:{stat['favorite']:,} 粉:{stat['follower_count']:,}")
    
    # 生成可视化报告
    output_dir = config['paths']['output_dir']
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    print(f"\n📊 正在生成可视化报告...")
    try:
        create_and_save_visualizations(video_info, stats, output_dir)
        
        # 生成文件名（与visualizer.py中的逻辑保持一致）
        safe_title = "".join([c for c in video_info['title'] if c.isalpha() or c.isdigit() or c in (' ', '-')]).rstrip()
        filename = os.path.join(output_dir, f"{bvid}_{safe_title}.png")
        
        print(f"✅ 报告生成成功!")
        print(f"📁 保存位置: {filename}")
        return True
        
    except Exception as e:
        print(f"❌ 生成报告时出错: {e}")
        if debug:
            import traceback
            traceback.print_exc()
        return False

async def main():
    parser = argparse.ArgumentParser(description='手动导出视频数据分析报告')
    parser.add_argument('--bvid', help='指定要导出的视频BV号')
    parser.add_argument('--debug', action='store_true', help='显示详细调试信息')
    parser.add_argument('--list', action='store_true', help='列出所有可导出的视频')
    
    args = parser.parse_args()
    
    # 初始化数据库管理器
    db_path = config['paths']['database_file']
    db_manager = DatabaseManager(db_path)
    await db_manager.initialize()
    
    try:
        if args.list:
            await list_available_videos(db_manager)
        else:
            success = await export_video_data(db_manager, args.bvid, args.debug)
            if not success:
                sys.exit(1)
    finally:
        db_manager.close()

if __name__ == "__main__":
    asyncio.run(main())