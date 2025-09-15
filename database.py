# database.py
import sqlite3
import logging
import asyncio
from datetime import datetime

# This class is now thread-safe and asyncio-safe for writes.
class DatabaseManager:
    def __init__(self, db_file):
        self.db_file = db_file
        self.conn = sqlite3.connect(db_file, timeout=15, check_same_thread=False)
        self.write_queue = asyncio.Queue()
        self.lock = asyncio.Lock() # Lock is still useful for read operations

    async def initialize(self):
        async with self.lock:
            try:
                cursor = self.conn.cursor()
                cursor.execute('''CREATE TABLE IF NOT EXISTS videos (bvid TEXT PRIMARY KEY, aid INTEGER, title TEXT, series_title TEXT, pub_timestamp INTEGER, is_processed BOOLEAN DEFAULT 0)''')
                cursor.execute('''CREATE TABLE IF NOT EXISTS stats_log (log_id INTEGER PRIMARY KEY AUTOINCREMENT, bvid TEXT, timestamp INTEGER, view INTEGER, danmaku INTEGER, reply INTEGER, favorite INTEGER, coin INTEGER, share INTEGER, like_count INTEGER, follower_count INTEGER, FOREIGN KEY(bvid) REFERENCES videos(bvid))''')
                cursor.execute('''CREATE TABLE IF NOT EXISTS videos_for_prediction (bvid TEXT PRIMARY KEY, pub_timestamp INTEGER)''')
                self.conn.commit()
            except Exception as e:
                logging.error(f"创建数据库表失败: {e}")

    # --- Write operations now put tasks on the queue --- 
    async def add_video(self, video_info):
        await self.write_queue.put(("add_video", video_info))
        return True # Assume success, writer will handle errors

    async def log_stats(self, bvid, stats, follower_count):
        await self.write_queue.put(("log_stats", (bvid, stats, follower_count)))

    async def mark_video_as_processed(self, bvid):
        await self.write_queue.put(("mark_video_as_processed", bvid))

    # --- The Database Writer Coroutine --- 
    async def writer_loop(self):
        logging.info("数据库写入器已启动。")
        while True:
            try:
                # Get a task from the queue
                task_type, data = await self.write_queue.get()
                
                # Execute the blocking database operation in a separate thread
                await asyncio.to_thread(self._execute_write, task_type, data)

                # Signal that the task is done
                self.write_queue.task_done()
            except Exception as e:
                # This catches errors in getting from the queue or scheduling the thread
                logging.error(f"数据库写入器发生严重错误: {e}", exc_info=True)

    def _execute_write(self, task_type, data):
        """
        Synchronous method to perform database writes.
        This is designed to be run in a separate thread via asyncio.to_thread.
        """
        try:
            cursor = self.conn.cursor()
            if task_type == "add_video":
                # Using INSERT OR IGNORE to handle duplicates gracefully
                cursor.execute('''INSERT OR IGNORE INTO videos (bvid, aid, title, series_title, pub_timestamp, is_processed) 
                                  VALUES (?, ?, ?, ?, ?, ?)''', 
                               (data['bvid'], data['aid'], data['title'], data['series_title'], data['pub_timestamp'], False))
                if cursor.rowcount > 0:
                    logging.info(f"队列写入：新视频 {data['title']}")
                else:
                    # This case is not an error, just a notification.
                    logging.info(f"视频 {data['bvid']} 已存在，跳过添加。")

            elif task_type == "log_stats":
                bvid, stats, followers = data
                timestamp = int(datetime.now().timestamp())
                
                # Ensure stats is a dict, provide default if it's None or something else
                if not isinstance(stats, dict):
                    stats = {}
                    
                cursor.execute('''INSERT INTO stats_log (bvid, timestamp, view, danmaku, reply, favorite, coin, share, like_count, follower_count)
                                  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                               (bvid, timestamp, stats.get('view', 0), stats.get('danmaku', 0), stats.get('reply', 0),
                                stats.get('favorite', 0), stats.get('coin', 0), stats.get('share', 0),
                                stats.get('like', 0), followers))
                logging.info(f"队列写入：BVID:{bvid} 的新数据快照。")

            elif task_type == "mark_video_as_processed":
                cursor.execute("UPDATE videos SET is_processed = 1 WHERE bvid = ?", (data,))
                logging.info(f"队列写入：BVID:{data} 已标记为处理完成。" )

            elif task_type == "replace_videos_for_prediction":
                cursor.execute("DELETE FROM videos_for_prediction")
                videos_to_insert = [(v['bvid'], v['created']) for v in data]
                cursor.executemany("INSERT INTO videos_for_prediction (bvid, pub_timestamp) VALUES (?,?)", videos_to_insert)
                logging.info(f"队列写入：已更新用于预测的 {len(videos_to_insert)} 个视频。")
            
            elif task_type == "add_videos_batch":
                # Batch insert multiple videos
                new_videos_count = 0
                for video in data:
                    cursor.execute('''INSERT OR IGNORE INTO videos (bvid, aid, title, series_title, pub_timestamp, is_processed) 
                                      VALUES (?, ?, ?, ?, ?, ?)''', 
                                   (video['bvid'], video['aid'], video['title'], video['series_title'], video['pub_timestamp'], False))
                    if cursor.rowcount > 0:
                        new_videos_count += 1
                
                if new_videos_count > 0:
                    logging.info(f"队列写入：批量添加了 {new_videos_count} 个新视频（总共处理 {len(data)} 个）")
                else:
                    logging.info(f"队列写入：批量处理 {len(data)} 个视频，所有视频均已存在")
            
            # Commit the transaction
            self.conn.commit()
        except Exception as e:
            logging.error(f"数据库后台写入时发生错误: {e}", exc_info=True)
            # Rollback in case of error
            self.conn.rollback()

    # --- Read operations still use a lock for safety --- 
    async def get_unprocessed_video(self):
        async with self.lock:
            # ... (rest of the read methods are the same)
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM videos WHERE is_processed = 0 ORDER BY pub_timestamp DESC LIMIT 1 OFFSET 1")
            row = cursor.fetchone()
            if row:
                columns = [desc[0] for desc in cursor.description]
                return dict(zip(columns, row))
            return None

    async def get_latest_video(self):
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM videos ORDER BY pub_timestamp DESC LIMIT 1")
            row = cursor.fetchone()
            if row: 
                columns = [desc[0] for desc in cursor.description]
                return dict(zip(columns, row))
            return None

    async def get_stats_for_video(self, bvid):
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM stats_log WHERE bvid = ? ORDER BY timestamp ASC", (bvid,))
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]

    async def replace_videos_for_prediction(self, videos):
        """ Replaces all videos in the prediction table with a new list. """
        await self.write_queue.put(("replace_videos_for_prediction", videos))

    async def get_videos_for_prediction(self):
        """ Gets all video timestamps from the prediction table. """
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT pub_timestamp FROM videos_for_prediction ORDER BY pub_timestamp DESC")
            return [row[0] for row in cursor.fetchall()]

    # --- New methods for enhanced video management ---
    
    async def has_videos(self):
        """Check if the videos table has any records."""
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM videos")
            count = cursor.fetchone()[0]
            return count > 0
    
    async def get_video_count(self):
        """Get the total number of videos in the database."""
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM videos")
            return cursor.fetchone()[0]
    
    async def get_latest_videos_count(self, count):
        """Get the latest N videos from the database."""
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM videos ORDER BY pub_timestamp DESC LIMIT ?", (count,))
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
    
    async def video_exists(self, bvid):
        """Check if a video with the given BVID exists in the database."""
        async with self.lock:
            cursor = self.conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM videos WHERE bvid = ?", (bvid,))
            count = cursor.fetchone()[0]
            return count > 0
    
    async def add_videos_batch(self, videos_list):
        """Add multiple videos to the queue for batch processing."""
        await self.write_queue.put(("add_videos_batch", videos_list))
        return True

    def close(self):
        self.conn.close()
