# IR Studio 2.0

独立的 Home Assistant 红外工作台。当前版本为 **2.0.0-beta.2**，集成域为 `ir_studio_v2`，面向 Home Assistant Core **2026.12.0**。

## 通过 HACS 安装

1. 打开 Home Assistant 侧栏的 **HACS**，点右上角 **⋮ → 自定义仓库**。
2. 添加仓库 `https://github.com/lanpili/IR-Studio-2.0`，类别选择 **集成（Integration）**。
3. 打开 **IR Studio 2.0**，选择 **下载**。如果版本列表隐藏了预发布，启用 **显示测试版本** 并选择 `v2.0.0-beta.2`。如果只显示默认分支，可以选择 `main`。
4. 重启 Home Assistant。确认 HA 的 MQTT 集成已连接到 Zigbee2MQTT 使用的 Broker，再前往 **设置 → 设备与服务 → 添加集成**，搜索 **IR Studio 2.0**。

[用 My Home Assistant 在 HACS 中打开仓库](https://my.home-assistant.io/redirect/hacs_repository/?owner=lanpili&repository=IR-Studio-2.0&category=integration)

## 手动安装

1. 从 [预发布页面](https://github.com/lanpili/IR-Studio-2.0/releases/tag/v2.0.0-beta.2) 下载安装包。将 ZIP 中的 `custom_components/ir_studio_v2` 解压到 Home Assistant 配置目录的 `custom_components` 下，保留目录名。
2. 重启 Home Assistant。确认 **MQTT** 集成已连接到 Zigbee2MQTT 使用的 Broker。
3. 前往 **设置 → 设备与服务 → 添加集成**，搜索 **IR Studio 2.0** 并完成配置。
4. 管理员可在侧栏打开 **IR Studio 2.0**。桥接网络通过保留的 `<base_topic>/bridge/devices` 清单发现，支持自定义及多级主题。MQTT 用户需要能订阅 `#`，并能向对应设备的 `<base_topic>/<friendly_name>/set` 发布消息。

## 使用

- **设备**。依照 Zigbee2MQTT 提供的能力识别发送、接收和学习功能。同一网络内修改 Zigbee2MQTT 友好名称会更新设备显示名称和发送主题，保留注册身份。可在 HA 原生设备页删除，随后在 IR Studio 面板选择 **重新添加**。更换 Zigbee2MQTT 的 `base_topic` 会改变该网络中设备的身份。
- **学习与发送**。选中设备，开始学习并按下实体遥控器的按键。接收后为指令命名和分组，再从任一可用发射器发送。学习有 15 秒窗口，可取消。支持在 HA 自动化中调用 `ir_studio_v2.send`，需提供设备 ID 和指令 ID。设备 ID 可在设备卡片展开查看，指令 ID 是导出 JSON 的 `commands` 对象键。
- **共享指令库**。支持搜索、修改名称与分组、删除、导出和本地 JSON 上传。相同 ID 且内容相同的项目可重复导入。存在冲突时，文件整体拒绝。导出包含共享指令和导入的空调码库。
- **空调码库**。内置 SmartIR 编号 1000（Toyotomi AKIRA GAN/GAG-A128 VL）。可上传其他设备的 SmartIR Broadlink Base64 空调 JSON。码库须包含关机码与所列温度、模式和风速组合的完整指令。上传上限为 2 MB。
- **虚拟空调与窗帘**。空调选择发射器和适用码库。窗帘选择打开、关闭指令，可加停止指令。HA 会生成原生 `climate` 和 `cover` 实体。红外控制采用推定状态，窗帘没有位置反馈。
- **HomeKit**。使用 HA 自带的 **HomeKit Bridge**，将需要的虚拟空调和窗帘实体加入桥接后配对。支持的操作由 HomeKit 和实体能力决定。空调设定温度会对齐到码库支持的最近温度。
- **语言**。面板跟随 HA 的语言设置，提供简体中文、繁体中文、日文和英文。

## 卸载

如需留存指令，先从面板导出。前往 **设置 → 设备与服务**，删除 **IR Studio 2.0** 配置条目。HA 会清理该条目的设备和实体，集成会删除 `.storage/ir_studio_v2.library`。随后删除 `custom_components/ir_studio_v2` 并重启 HA。

旧版与新版分别拥有集成域、安装目录、设备标识和存储。新版安装包只包含 `custom_components/ir_studio_v2` 及项目说明。

## 参考

- [源码研究与实现决策](docs/research.md)
- [测试记录及复现方法](docs/testing.md)
- [SmartIR 代码数据与许可证](custom_components/ir_studio_v2/catalog/NOTICE.md)
