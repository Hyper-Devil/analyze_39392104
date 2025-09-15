
import pandas as pd
import configparser
import logging

class PredictionManager:
    def __init__(self):
        # 内存缓存预测结果
        self._avg_days = None
        self._std_days = None
        self._last_update_time = None

    def update_prediction_cache(self, avg_days, std_days):
        """更新内存中的预测结果缓存"""
        self._avg_days = avg_days
        self._std_days = std_days
        self._last_update_time = pd.Timestamp.now()
        logging.info(f"预测缓存已更新：平均周期={avg_days:.2f}天, 标准差={std_days:.2f}天")

    def get_prediction_data(self):
        """获取当前缓存的预测数据"""
        if self._avg_days is None or self._std_days is None:
            # 返回默认值
            return 7.0, 3.0
        return self._avg_days, self._std_days

    def calculate_update_cycle(self, timestamps):
        """根据时间戳列表计算更新周期和标准差"""
        if len(timestamps) < 2:
            return 7.0, 3.0  # 如果数据不足，返回默认值

        df = pd.DataFrame(sorted(timestamps), columns=['timestamp'])
        # 计算间隔，单位为天
        intervals = df['timestamp'].diff().dropna() / (3600 * 24)
        
        avg_days = intervals.mean()
        std_days = intervals.std()

        # 如果标准差是NaN（例如只有一个间隔），则提供一个基于平均值的合理默认标准差
        if pd.isna(std_days):
            std_days = max(1.0, avg_days * 0.4) # 取平均值的40%和1天中的较大者

        return avg_days, std_days
