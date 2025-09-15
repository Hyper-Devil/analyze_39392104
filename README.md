# Bilibili 视频数据分析工具

这是一个用于监控和分析B站特定UP主视频数据的自动化工具。该工具能够智能预测视频发布时间，并进行持续的数据追踪和可视化分析。

## 功能特性

- 🔍 **智能预测**: 基于历史数据预测UP主视频发布时间
- 📊 **数据追踪**: 自动追踪视频的播放量、弹幕数、评论数等数据
- 📈 **可视化分析**: 生成详细的数据分析图表和报告
- ⏰ **智能调度**: 采用三阶段调度策略（安全期-衰减逼近期-高频蹲点期）
- 🌙 **休眠模式**: 支持夜间休眠，节省资源
- 📝 **日志记录**: 完整的操作日志记录

## 安装和设置

### 1. 激活虚拟环境

首先激活您的Python虚拟环境：

```bash
# 如果使用venv
source venv/bin/activate

# 或者如果使用conda
conda activate your_env_name
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置设置

编辑 `config.ini` 文件，根据需要调整以下配置：

- **监控目标**: 修改 `[bilibili]` 部分的 `uid` 为您要监控的UP主ID
- **文件路径**: 确认 `[paths]` 部分的路径设置符合您的需求
- **调度频率**: 根据UP主的更新频率调整 `[SCHEDULING]` 参数
- **休眠时间**: 设置合适的 `[sleep_mode]` 来节省资源
- **追踪强度**: 根据需要调整 `[TRACKING]` 参数的数据收集频率

### 4. 创建必要目录

程序会自动创建所需目录，但您也可以手动创建：

```bash
mkdir -p logs output
```

## 使用方法

### 主要命令

#### 1. 启动主程序

```bash
python main.py
```

#### 2. 导出当前视频数据分析（调试模式）

```bash
python3 export_current_video.py --debug
```

### 其他有用命令

```bash
# 导出指定视频的数据
python3 export_current_video.py --bvid BV1234567890

# 列出所有可导出的视频
python3 export_current_video.py --list

# 导出最新视频（无调试信息）
python3 export_current_video.py
```

## 配置说明

### config.ini 配置文件详解

#### [bilibili] - B站账号配置
```ini
uid = 39392104  # 要监控的B站用户的UID
```

#### [paths] - 文件路径配置
```ini
database_file = bilibili_data.db     # 数据库文件存放路径
log_file = logs/bili_analysis.log    # 日志文件存放路径
output_dir = output/                 # 可视化图表输出目录
```

#### [settings] - 基本设置
```ini
lookback_videos_for_prediction = 16  # 用于计算平均更新周期的历史视频数量
```

#### [SCHEDULING] - 检查更新任务的智能预测参数
系统采用三阶段智能调度策略：

**当前配置值：**
```ini
safe_period_check_interval_minutes = 1440    # 安全期：低频巡查间隔（分钟）
pre_update_check_interval_minutes = 60       # 高频蹲点期：峰值频率监控间隔（分钟）
avg_update_cycle_days = 6.00                 # 平均更新周期（天）
std_dev_update_cycle_days = 2.80            # 更新周期标准差（天）
```

**三阶段调度说明：**
1. **安全期**: 低频检查（每1440分钟 = 24小时检查一次）
2. **衰减逼近期**: 根据预测算法渐进式提高检查频率
3. **高频蹲点期**: 高频监控（每60分钟检查一次）

#### [sleep_mode] - 夜间休眠模式设定
```ini
sleep_start_hour = 0                 # 休眠开始时间（24小时制）
sleep_end_hour = 8                   # 休眠结束时间（24小时制）
sleep_exemption_hours = 24           # 数据追踪任务不受休眠限制的时长（小时）
```

#### [TRACKING] - 数据追踪任务的平滑衰减曲线参数
数据追踪采用三阶段平滑衰减曲线：

**当前配置值：**
```ini
golden_period_hours = 36             # 黄金期时长（小时）
golden_period_interval_minutes = 20  # 黄金期数据收集间隔（分钟）
decay_duration_hours = 36            # 衰减期时长（小时）
long_tail_interval_minutes = 720     # 长尾期数据收集间隔（分钟）
```

**三阶段追踪说明：**
1. **黄金期**: 高频数据收集（36小时内，每20分钟收集一次）
2. **衰减期**: 逐渐降低频率（接下来36小时，频率平滑衰减）
3. **长尾期**: 低频维护（每720分钟 = 12小时收集一次）

## 输出文件

- **日志文件**: `logs/bili_analysis.log`
- **数据库**: `bilibili_data.db`
- **可视化图表**: `output/` 目录下的PNG文件
- **分析报告**: `analysis_report.txt`

## 依赖包

- `bilibili-api-python`: B站API接口
- `apscheduler`: 任务调度
- `pandas`: 数据处理
- `matplotlib`: 图表生成
- `numpy`: 数值计算

## 配置优化建议

### 针对不同UP主类型的配置建议

#### 高频更新UP主（日更或频繁更新）
```ini
[SCHEDULING]
safe_period_check_interval_minutes = 720    # 减少安全期间隔至12小时
pre_update_check_interval_minutes = 30      # 提高蹲点期频率至30分钟

[TRACKING]
golden_period_hours = 24                    # 缩短黄金期至24小时
golden_period_interval_minutes = 15         # 提高黄金期频率至15分钟
```

#### 低频更新UP主（周更或月更）
```ini
[SCHEDULING]
safe_period_check_interval_minutes = 2880   # 延长安全期至48小时
avg_update_cycle_days = 14.00               # 调整为实际平均更新周期

[TRACKING]
golden_period_hours = 48                    # 延长黄金期至48小时
decay_duration_hours = 72                   # 延长衰减期至72小时
```

#### 夜间优化配置
```ini
[sleep_mode]
sleep_start_hour = 1                        # 凌晨1点开始休眠
sleep_end_hour = 7                          # 早上7点结束休眠
sleep_exemption_hours = 12                  # 新视频发布后12小时内不休眠
```

### 性能调优

- **网络较差环境**: 适当增加各种 `interval_minutes` 参数
- **服务器资源有限**: 减少 `lookback_videos_for_prediction` 数量
- **高精度需求**: 减少 `golden_period_interval_minutes` 和 `pre_update_check_interval_minutes`


## 配置文件示例

### 完整的 config.ini 配置示例
```ini
[bilibili]
# 要监控的b站用户的uid（示例：某知名UP主）
uid = 39392104

[paths]
# 数据库文件的存放路径
database_file = bilibili_data.db
# 日志文件的存放路径
log_file = logs/bili_analysis.log
# 可视化图表的输出目录
output_dir = output/

[settings]
# 用于计算平均更新周期的历史视频数量
lookback_videos_for_prediction = 16

[SCHEDULING]
# 安全期：低频巡查模式的间隔（分钟）
safe_period_check_interval_minutes = 1440
# 高频蹲点期：峰值频率监控的间隔（分钟）
pre_update_check_interval_minutes = 60
# 平均更新周期（天）
avg_update_cycle_days = 6.00
# 更新周期标准差（天）
std_dev_update_cycle_days = 2.80

[sleep_mode]
# 休眠开始小时 (24小时制, 0-23)
sleep_start_hour = 0
# 休眠结束小时 (24小时制, 0-23)
sleep_end_hour = 8
# 数据追踪任务不受休眠限制的时长（小时）
sleep_exemption_hours = 24

[TRACKING]
# 黄金期时长（小时）
golden_period_hours = 36
# 黄金期间隔（分钟）
golden_period_interval_minutes = 20
# 衰减期时长（小时）
decay_duration_hours = 36
# 长尾期间隔（分钟）
long_tail_interval_minutes = 720
```

## 许可证

请遵守B站的服务条款。