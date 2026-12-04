# Beta.3 开发进度与码库来源

## 交付范围

| 功能 | 实现 |
| --- | --- |
| 全局共享库 | 稳定的分组和指令 ID，组名全局唯一，功能名组内唯一。分组与指令管理、组级导入导出、重新学习与跨网络发送。 |
| 学习 | 分组内启动，倒计时、取消、重试、结果检查、单独选择测试发射器及保存后继续学习。 |
| 码库 | 品牌、设备型号、遥控器型号和设备类型检索，按需下载、离线保存、SmartIR 手动更新及本地文件导入。 |
| 匹配 | 脉冲模式检索加 HA 红外协议解析或完整时序校验，支持多次采集，显示候选并等待用户测试确认。 |
| 虚拟设备 | 继续通过 HA 原生实体和 HomeKit Bridge 工作。每个设备绑定一个发射器，可更换而保留实体 ID。支持额外按钮及自定义遥控器映射。 |
| 前端 | 六个页面、可折叠分组，以及用于学习、匹配和创建虚拟设备的弹窗向导。 |
| 兼容性 | 读取 Beta.2 存储并保留原有指令 ID 和虚拟设备引用，兼容 Beta.2 导出。 |

## 数据与协议

- **SmartIR**（MIT）用于空调和通用码库。索引基于提交 `3dca407e3c475b57c02c08b97ae521a4ef0bbf43`。可用档案包含 Broadlink Base64、Pronto 及可解码的 ESPHome/LOOKin 原始时序。空调保存完整温度、模式、风速和可用的摆风状态。根据上游元数据，如果档案没有独立的遥控器型号字段，型号搜索会使用上游提供的设备和遥控器名称。手动更新先检查 SmartIR 的许可证，再解析最新同文件数据。 [SmartIR 项目](https://github.com/smartHomeHub/SmartIR)
- **Flipper-IRDB**（CC0 1.0）仅索引快照 `d126fb1b6f1e114c52b4a8c19839ea65e3a9c24d` 中在许可分界提交 `2319685f2cbf0cd3f809609622cade14d24fb819` 之后出现的路径。生成时同时排除了可在分界树找到的同内容旧信号及 `_Converted_` 目录。数据包含兼容的 raw、NEC/NECext、RC5/RC5X、RC6、Sony SIRC 类型，混合协议遥控器只导入可解码的命令。历史目录中的窗帘文件没有纳入索引，用户可导入自己的合法 `.ir` 文件或从实体遥控器学习。 [Flipper-IRDB 许可说明](https://github.com/Lucaslhm/Flipper-IRDB#readme)
- **IRremoteESP8266**（LGPL 2.1）用于对照协议与状态字段。集成使用 HA 已依赖的 **infrared-protocols**（MIT）解析 NEC/Sony/RC5/RC6 和适用的空调协议，并编码受支持的 Flipper 解析格式。成熟空调码库的完整报文直接转换为时序。 [IRremoteESP8266](https://github.com/crankyoldgit/IRremoteESP8266) · [infrared-protocols](https://github.com/home-assistant-libs/infrared-protocols)
- **OtterIR**（MIT）的 Flipper 文件导入、结构化遥控器目录及 Broadlink 转换作为参考。Beta.3 沿用 IR Studio 原有的学习、MQTT 发送和 HA 实体路径。 [OtterIR 研究记录](research.md)

索引包含 314 份空调档案和 149 份通用档案。日本品牌包括大金 26 份、三菱电机 19 份、三菱重工 12 份、松下 16 份、日立 9 份、东芝 3 份、富士通 15 份、夏普 3 份。档案可能列出多个机型，数量不代表逐型号硬件验证。

识别需要与索引中的报文相符。部分遥控器会因未收录的额外状态、协议版本或接收器截断而查不到。空调仅提供档案实际包含的摆风和状态组合。传统 ZS06 路径继承 38 kHz 发送限制。

码库元数据和指纹可由 `tools/build_catalog_index.py` 重新生成。使用 HA Core 2026.12.0 Python 环境，提供上述上游检出目录、两仓库提交号，以及许可分界树中每个 `.ir` 路径到 SHA-256 的 JSON 映射。数据文件随部署一起提供，信号档案按需拉取。
