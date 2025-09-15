# visualizer.py
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import logging
import os
import warnings

# 抑制字体相关的警告
warnings.filterwarnings('ignore', category=UserWarning, module='matplotlib.*')
warnings.filterwarnings('ignore', message='.*font.*')

# 解决matplotlib中文显示问题 - 使用系统可用的字体
import matplotlib.font_manager as fm

def get_chinese_font():
    """获取系统中可用的中文字体"""
    # macOS上常见的中文字体
    fonts_to_try = [
        'PingFang SC',      # macOS 默认中文字体
        'Hiragino Sans GB', # macOS 中文字体
        'STHeiti',          # macOS 黑体
        'Arial Unicode MS', # 包含中文的Arial
        'SimHei',           # Windows/Linux 黑体
        'Microsoft YaHei',  # Windows 雅黑
        'DejaVu Sans'       # 备用字体
    ]
    
    available_fonts = [f.name for f in fm.fontManager.ttflist]
    
    for font in fonts_to_try:
        if font in available_fonts:
            return font
    
    # 如果没有找到合适的中文字体，使用默认字体但不显示中文警告
    return 'DejaVu Sans'

# 设置字体
chinese_font = get_chinese_font()
plt.rcParams['font.sans-serif'] = [chinese_font]
plt.rcParams['axes.unicode_minus'] = False  # 解决负号显示问题

def create_and_save_visualizations(video_info, stats_data, output_dir):
    if not stats_data:
        logging.warning(f"视频 {video_info['bvid']} 没有找到任何统计数据，无法生成图表。")
        return

    bvid = video_info['bvid']
    title = video_info['title']
    
    df = pd.DataFrame(stats_data)
    df['datetime'] = pd.to_datetime(df['timestamp'], unit='s')
    df.set_index('datetime', inplace=True)

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        
    # 清理标题中的非法文件名字符
    safe_title = "".join([c for c in title if c.isalpha() or c.isdigit() or c in (' ', '-')]).rstrip()
    filename = os.path.join(output_dir, f"{bvid}_{safe_title}.png")

    fig, axs = plt.subplots(3, 1, figsize=(15, 20), sharex=True)
    fig.suptitle(f'《{title}》 - 数据分析报告', fontsize=20)

    # 1. 播放量相关数据
    axs[0].plot(df.index, df['view'], label='播放量', color='blue', marker='o')
    ax0_twin = axs[0].twinx()
    ax0_twin.plot(df.index, df['danmaku'], label='弹幕数', color='orange', linestyle='--')
    axs[0].set_ylabel('播放量', color='blue')
    ax0_twin.set_ylabel('弹幕数', color='orange')
    axs[0].legend(loc='upper left')
    ax0_twin.legend(loc='upper right')
    axs[0].set_title('播放 & 弹幕趋势')
    axs[0].grid(True)
    
    # 2. 互动数据
    axs[1].plot(df.index, df['like_count'], label='点赞数', color='red', marker='.')
    axs[1].plot(df.index, df['coin'], label='投币数', color='green', marker='.')
    axs[1].plot(df.index, df['favorite'], label='收藏数', color='purple', marker='.')
    axs[1].set_title('核心互动数据趋势')
    axs[1].set_ylabel('数量')
    axs[1].legend()
    axs[1].grid(True)

    # 3. 粉丝增长数据
    initial_followers = df['follower_count'].iloc[0]
    df['fan_growth'] = df['follower_count'] - initial_followers
    
    axs[2].plot(df.index, df['follower_count'], label='总粉丝数', color='cyan')
    ax2_twin = axs[2].twinx()
    ax2_twin.plot(df.index, df['fan_growth'], label='发布后涨粉数', color='magenta', linestyle=':')
    axs[2].set_ylabel('总粉丝数', color='cyan')
    ax2_twin.set_ylabel('此视频发布后涨粉数', color='magenta')
    axs[2].set_title('粉丝数量变化')
    axs[2].legend(loc='upper left')
    ax2_twin.legend(loc='upper right')
    axs[2].grid(True)

    # 格式化X轴
    formatter = mdates.DateFormatter('%m-%d %H:%M')
    plt.gca().xaxis.set_major_formatter(formatter)
    plt.gcf().autofmt_xdate() # 自动旋转日期标签

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    
    try:
        plt.savefig(filename)
        logging.info(f"图表已保存到: {filename}")
    except Exception as e:
        logging.error(f"保存图表失败: {e}")
    finally:
        plt.close(fig)
