# 测试记录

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
