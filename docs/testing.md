# 测试记录

## Beta.10

- 隔离 HA Core 2026.12.0、Mosquitto 和 Chromium。运行 core_smoke、beta3_smoke 做回归，随后在最终状态读取修复上运行 switch_smoke。原生实体行只有一个滑块，点击 12 秒后仍开启，遥控卡关闭、可选按钮开启、网络离线拒发及恢复均通过。
- 重启测试 HA 后以 CHECK_RESTORE=1 复测通过。homekit_smoke 设置 IR_SWITCH 指向测试开关，通过 aiohomekit 配对、开关写入、MQTT 核对及 HA 与 HAP 回读。
- 未使用实体红外硬件、苹果家庭 App 或生产 HA。

## Beta.9

在独立 HA Core 2026.12.0、Chromium、Mosquitto 及 aiohomekit 环境按 Beta.8 步骤复跑 thermal_smoke.py 和 homekit_smoke.py。前者先验证默认 fan_only，随后从面板编辑同一设备，启用增强选项并重新校准。验证实体 ID 保持不变，模式为 off、cool、heat、auto，重复请求 auto 不重复发码。

配对客户端向原生 HeaterCooler 的 TargetHeaterCoolerState（B2）分别写入 2 与 0。MQTT 分别收到一次 HP10 Cool 和 Auto，逐条核对信号且没有多余指令。另验证制热目标、风量、自动风量、摆风、电源以及普通空调和窗帘。测试覆盖新配对的桥接协议，未在实体 HP10 或 iPhone 上验证，也未验证既有配对的苹果家庭缓存刷新。

## Beta.8

隔离环境为 HA Core 2026.12.0、Mosquitto、Chromium 和 aiohomekit。使用 Beta.6 记录的 HP10 文件。模拟 Zigbee2MQTT 清单和外部温度传感器，实际订阅 MQTT 消息并检查载荷。

- 浏览器从 HP10 共享组创建单个 climate，保留 10 项映射，无空调档案和额外按钮。手动校准没有发送红外。室温从 68°F 到 77°F，对应 20°C 到 25°C，传感器不可用时清空室温。
- 22→25°C 核对三次 Heat+，3→5 档核对两次 Fan+，卡片服务 Fan- 后推定为 4 档。验证自动后清空档位、直接加减各一步、冷风、摆风、夜间、重复关闭不重复切换。
- 使用 aiohomekit 配对新建的原生 HomeKit Bridge，写入 HeaterCooler 及其关联风扇服务。制热目标 22→23°C、风量低→中（校准 3 档，发送两次 Fan+）、摆风、自动风量和电源关闭均核对了对应 MQTT 信号及数量。原生 HeaterCooler 没有单独的 fan_only 入口。
- 复跑 core、panel、beta3、beta3_panel、beta4、beta4_panel、import、card 脚本。首次并行运行卡片和温控测试时两个订阅收到了彼此的发送，改为串行后均通过。未放宽断言。
- 复测须在可清空的独立 HA 中按 Beta.7 说明运行到 card，再执行 `python tests/thermal_smoke.py`。将其最后一行实体 ID 作为 `IR_THERMAL` 环境变量传给容器内的 homekit_smoke.py，使用最新 core_smoke.py 和测试令牌。各测试请串行运行。

未连接真实 HP10、红外发射器或 iPhone，不能据此确认实机响应、温度范围、升温键切换制热或苹果家庭 App 的具体布局。

## Beta.7

隔离实例使用 Home Assistant Core 2026.12.0、Mosquitto、Chromium 和模拟 Zigbee2MQTT 清单。沿用下方 Beta.6 的 HP10 样本及校验值。未在用户 HA 安装，未测试实体红外发射器或 Dyson 家电。

| 范围 | 实测结果 |
|---|---|
| Beta.6 升级 | 初次重启前后 HA Store 逐字节一致。比对原 14 台虚拟设备、分组、指令、档案和已注册按钮 ID。导入测试主动覆写的测试空调映射已恢复至快照值后复核。 |
| 导入和映射 | 五格式混合导入 14 条并预览。另从 HP10 共享组创建风扇，准确映射 10 条，不创建独立按钮。验证单实体、选择 5 个按钮、按钮按下、拒绝未确认删除、确认取消后主实体 ID 不变。 |
| 卡片 | Chromium 在面板、独立 Lovelace 测试仪表盘中加载卡片，使用可视化编辑器修改名称及顺序，逐个点击 HP10 10 个按键并核对实际 MQTT 载荷。长按 1.65 秒发送 2 至 3 次，松开后观察 0.9 秒无追加。 |
| 服务与自动化 | 直接调用 send_action，触发 HA 事件自动化执行 fan_down，均收到预期 MQTT 信号。 |
| 回归 | 双网络、嵌套主题、改名、离线无回退、换绑、学习、共享库、备份恢复、设备删除重加、面板布局、原生虚拟设备、非管理员限制和独立卸载通过。aiohomekit 与隔离 HA HomeKit Bridge 配对，空调及窗帘特征写入到达 MQTT。 |

复测仅限可清空的测试 HA。先在其 configuration.yaml 加入 `automation: !include ir-test.yaml`，将 `tests/automation.yaml` 放在同目录并更名为 ir-test.yaml。执行下方 core 至 beta4_panel 的脚本，再运行 `python tests/import_smoke.py /tmp/Dyson_HotCool_HP10.ir` 和 `python tests/card_smoke.py`。最后执行 homekit 和 isolation 脚本。后者会卸载测试集成。

[验证分支运行记录](https://github.com/lanpili/IR-Studio-2.0/actions/runs/50037629266) 中 hassfest 和 tests 通过。HACS 通过 9/10，唯一失败为仓库缺少有效 Topics。GitHub 对写入 Topics 返回 403。未绕过检查。当前结果见 [Validate](https://github.com/lanpili/IR-Studio-2.0/actions/workflows/validate.yml)。

## Beta.6

Beta.5 文件选择器仅读取第一个文件并限制为 JSON 和 .ir。后端将其余文本送入 JSON 解析，普通 IRDB 又会进入专用归档校验。Flipper 批量解析会跳过失败行。旧流程只保存指令组，创建虚拟设备是另外一步。未发现 HP10 RAW 文件本身损坏或 HA Store 普遍写入失败的证据。

在独立 HA Core 2026.12.0 容器、Mosquitto 和 Chromium 上运行。使用 [Flipper-IRDB 的公开 HP10 样本](https://raw.githubusercontent.com/Lucaslhm/Flipper-IRDB/677dcea60a8bcfb4071062bbb6bf518768505628/Air_Purifiers/Dyson/Dyson_HotCool_HP10.ir)，SHA-256 为 `636e379fc049265cb31d77912141c6028fbbd19e5166be4038b496d2e234eb75`。样本不随包分发。

- 在测试实例上依次执行 core、panel、beta3、beta3_panel、beta4、beta4_panel 对应的 `tests/*_smoke.py`。覆盖双网隔离、改名、离线、学习、重学、指定发射器、原生设备移除、虚拟设备、完整备份与恢复。
- 沿用该实例和测试令牌执行 `python tests/import_smoke.py /tmp/Dyson_HotCool_HP10.ir`。浏览器同时上传 5 种文件，HP10 为公开样本，其余 4 种为构造样本。预览 14 条，修改名称和映射，新建风扇。保存时 HA Store 重新读取并比较完整记录。导出后逐条比较 HP10 的 10 组有符号脉冲、38 kHz 载波和重复次数，订阅指定 MQTT 主题核对每次发送的载荷。
- 测试原生 fan.toggle 和 Fan+/Fan-/Heat+/Heat-/Cool 按钮、重复拒绝、覆盖保留 ID、现有空调附加按钮、过期预览、坏行提示、仅入库与删除。

测试边界为 MQTT 代理。模拟 Zigbee2MQTT 设备，未连接真实发射器或 Dyson 家电，未验证出光与物理响应。请勿在生产 HA 上运行上述脚本，初始化测试会移除测试集成及其数据。

## Beta.5

在隔离的 HA Core 2026.12.0 和 Chromium 中，从原生设备注册表移除一台模拟红外设备。验证它从红外设备页和发射器选项即时隐藏，另一 Zigbee2MQTT 网络的设备仍可见，并能从面板设置重新添加。已重跑双网络学习、发送、换绑与备份恢复回归测试。

## Beta.4

在隔离的 HA Core 2026.12.0、Mosquitto 与 Chromium 上增加完整备份及恢复、精确 MQTT 目标、换绑取消和向导预设测试。覆盖超过旧 3.5 MB 上限的备份、中途修改导致预检失效、冲突时不写入、缺失发射器的恢复、普通账户访问控制及设备映射测试。码库另用固定快照和模拟下载失败检查缓存、短信号、离线和无匹配状态。

在原有烟雾测试后运行 `tests/beta4_smoke.py` 和 `tests/beta4_panel_smoke.py`。`tests/profile_diagnostics_smoke.py` 在安装 HA Core 依赖的隔离容器运行，挂载 SmartIR 快照至 `/smartir`。

## Beta.3

新增自动化检查在隔离的 HA Core 2026.12.0 和 Mosquitto 上运行。测试包含：

- Beta.2 数据分组迁移，覆盖原指令 ID、同名旧指令及虚拟映射引用。
- 分组唯一性、同名跨组指令、重新学习、复制、移动及组级导入导出。
- 传统 ZS06 兼容路径学习，用另一台发射器试发，并验证指令可跨网络调用。
- 创建虚拟设备必须指定发射器；更换前后验证两个网络的 MQTT 输出主题，保持 HA 实体 ID，目标离线时不转发。
- 原生风扇、照明、媒体播放器、开关、按钮、遥控器与自定义遥控器服务。使用本地码库测试原生空调摆风报文。
- 真实 SmartIR 与 Flipper-IRDB 快照的索引搜索、时序抖动、多次采集候选匹配、摆风档案及无匹配处理。
- Chromium 的分组收展、学习和匹配弹窗、虚拟设备向导、发射器编辑以及手机、平板和桌面布局。

在原有测试之后运行 `python tests/beta3_smoke.py` 和 `python tests/beta3_panel_smoke.py`。需要在同一隔离实例完成 `tests/core_smoke.py` 的种子数据后运行。码库脚本在安装 HA Core 依赖的 Python 环境运行 `python tests/catalog_smoke.py /path/to/SmartIR /path/to/Flipper-IRDB`，使用 [Beta.3 文档](beta3.md) 指定的上游提交。该脚本从本地快照读取文件，覆盖断网测试环境下的索引匹配。

## 基线回归


在本地 Docker 网络中运行官方 `ghcr.io/home-assistant/home-assistant:2026.12.0` 与独立的 Mosquitto 2。HA 的 `/api/config` 返回 Core 版本 `2026.12.0`。通过 HA REST、WebSocket、设备注册表、MQTT、实际侧栏面板和 HomeKit Accessory Protocol 验证功能。

| 验证项 | 覆盖 |
| --- | --- |
| 发现和身份 | 两个 Zigbee2MQTT 主题前缀，其中一个为多级主题。两个网络使用相同友好名称与 IEEE 地址。检查能力筛选、同网络内含斜杠改名的实体和设备身份、桥接离线恢复。 |
| 收发 | 真实 Mosquitto 消息，时序格式与 Tuya Base64 格式。检查保留消息回放、无效信号、启动、取消、超时、属性主题及非保留发送。 |
| 共享库与空调码库 | 学习后保存、修改指令、SmartIR JSON 导入、导出后重复导入、冲突整批拒绝。 |
| HA 与 HomeKit | 原生 MQTT Infrared Discovery 与 IR Studio 并存。执行 HA 空调和窗帘服务。使用 aiohomekit 客户端与实际 HA HomeKit Bridge 配对并写入配件特征，核对 MQTT 指令。 |
| 前端 | Chromium 打开实际 HA 侧栏面板，检查特殊字符转义、搜索、发送、简体中文、繁体中文、日文、英文及 390 px 窄屏布局。 |
| 生命周期与权限 | 原生删除、保留清单阻止自动重建、重载后手动重加、普通账户 WebSocket 与服务权限、移除集成后核查面板、自有实体、存储和独立 MQTT 实体。 |

Zigbee2MQTT 输入由测试脚本向真实 MQTT Broker 发送。测试覆盖 HA Core 和 HomeKit 协议链路。物理发射器、空调、窗帘和 Apple 家庭 App 待独立安装阶段验证。

## 复现

1. 启动独立的官方 HA Core 2026.12.0 容器与 Mosquitto，将本项目的 `custom_components/ir_studio_v2` 只读挂载进 HA 容器。配置 HA 固定名称 `IR Studio 2.0 test` 并启用 `default_config`。
2. 在该测试实例上完成 HA 初始化，配置 MQTT 连接。准备管理员测试令牌并用环境变量 `IR_TEST_TOKEN` 提供。默认测试地址为 `http://127.0.0.1:18123`，可用 `IR_TEST_HA` 设置。
3. 安装本地测试依赖 `aiohttp` 与 `playwright`，顺序运行：

   ```bash
   python tests/core_smoke.py
   python tests/panel_smoke.py
   ```

   Chromium 默认为 `/usr/bin/chromium`，可用 `IR_TEST_CHROMIUM` 设置。浏览器脚本通过 `IR_BROWSER_TOKENS` 读取该测试 HA 的浏览器令牌 JSON。
4. 将 `tests/core_smoke.py` 和 `tests/homekit_smoke.py` 复制到测试 HA 容器的临时目录。在容器内用自带的 aiohomekit 运行 `homekit_smoke.py`，传入管理员测试令牌，HA 默认地址为 `http://127.0.0.1:8123`。
5. 最后运行 `python tests/isolation_smoke.py` 并在测试容器中确认 `/config/.storage/ir_studio_v2.library` 已移除。

脚本会在固定名称的隔离实例创建和删除测试条目。测试数据包括虚拟空调与窗帘、HomeKit 桥接、虚拟 MQTT IR 设备和一次性普通用户。
