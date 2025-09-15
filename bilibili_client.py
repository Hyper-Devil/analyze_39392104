# bilibili_client.py
import re
import logging
from bilibili_api import user, video

class BilibiliClient:
    def __init__(self, uid):
        self.uid = uid
        self.user = user.User(uid)

    async def get_user_info(self):
        """获取用户信息，主要是粉丝数"""
        try:
            # 获取用户统计信息（包含粉丝数）
            stats = await self.user.get_user_info()
            # B站API中粉丝数可能在不同字段中，尝试多个可能的字段
            follower_count = 0
            
            # 尝试获取关注者统计数据
            try:
                relation_stat = await self.user.get_relation_info()
                follower_count = relation_stat.get('follower', 0)
            except:
                # 如果获取关注信息失败，尝试其他方法
                try:
                    stat_info = await self.user.get_user_info()
                    # 有些情况下可能在其他字段
                    follower_count = stat_info.get('fans', 0) or stat_info.get('follower', 0)
                except:
                    logging.warning("无法获取粉丝数，使用默认值0")
                    follower_count = 0
            
            return {"follower_count": follower_count}
        except Exception as e:
            logging.error(f"获取用户信息失败: {e}")
            return {"follower_count": 0}

    async def get_latest_videos(self, ps=5):
        """获取最新的视频列表"""
        try:
            videos = await self.user.get_videos(ps=ps)
            return videos.get('list', {}).get('vlist', [])
        except Exception as e:
            logging.error(f"获取视频列表失败: {e}")
            return []

    async def get_video_stats(self, bvid):
        """获取单个视频的详细统计数据"""
        try:
            v = video.Video(bvid=bvid)
            info = await v.get_info()
            return info.get('stat', {})
        except Exception as e:
            logging.error(f"获取视频 {bvid} 统计数据失败: {e}")
            return None

    @staticmethod
    def extract_series_title(title):
        """
        从标题中智能提取系列名称。
        优先匹配【】或《》中的内容，如果没有，则使用整个标题。
        """
        match = re.search(r'[【《](.*?)[》】]', title)
        if match:
            return match.group(1).strip()
        # 如果没有特殊括号，可以添加更多规则，例如按空格或特定关键字分割
        # 为简化，这里如果没有匹配，就返回原标题作为系列
        return title.strip()
