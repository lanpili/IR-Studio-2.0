# IR Studio 2.0

独立的 Home Assistant 红外工作台。当前版本为 **2.0.0-beta.4**，集成域为 `ir_studio_v2`，面向 Home Assistant Core **2026.12.0**。

## 通过 HACS 安装

1. 打开 Home Assistant 侧栏的 **HACS**，点右上角 **⋮ → 自定义仓库**。
2. 添加仓库 `https://github.com/lanpili/IR-Studio-2.0`，类别选择 **集成（Integration）**。
3. 打开 **IR Studio 2.0**，选择 **下载**。如果版本列表隐藏了预发布，启用 **显示测试版本** 并选择 `v2.0.0-beta.4`。如果只显示默认分支，可以选择 `main`。
4. 重启 Home Assistant。确认 HA 的 MQTT 集成已连接到 Zigbee2MQTT 使用的 Broker，再前往 **设置 → 设备与服务 → 添加集成**，搜索 **IR Studio 2.0**。

[用 My Home Assistant 在 HACS 中打开仓库](https://my.home-assistant.io/redirect/hacs_repository/?owner=lanpili&repository=IR-Studio-2.0&category=integration)

## 手动安装

1. 从 [预发布页面](https://github.com/lanpili/IR-Studio-2.0/releases/tag/v2.0.0-beta.4) 下载安装包。将 ZIP 中的 `custom_components/ir_studio_v2` 解压到 Home Assistant 配置目录的 `custom_components` 下，保留目录名。
2. 重启 Home Assistant。确认 **MQTT** 集成已连接到 Zigbee2MQTT 使用的 Broker。
3. 前往 **设置 → 设备与服务 → 添加集成**，搜索 **IR Studio 2.0** 并完成配置。
4. 管理员可在侧栏打开 **IR Studio 2.0**。桥接网络通过保留的 `<base_topic>/bridge/devices` 清单发现，支持自定义及多级主题。MQTT 用户需要能订阅 `#`，并能向对应设备的 `<base_topic>/<friendly_name>/set` 发布消息。

## 使用

侧栏分为 **概览、红外设备、共享指令库、红外码库、虚拟设备、设置**。面板跟随 Home Assistant 的配色，支持简体中文、英文，并保留繁体中文和日文翻译。

- **红外设备**。通过 MQTT 自动发现各 Zigbee2MQTT 网络的受支持设备。网络内改名保留设备身份。可在 HA 原生设备页移除设备，再在 IR Studio 的设备页重新添加。
- **共享指令库**。先创建遥控器分组，再点击 **＋ 学习新指令**。学习设备和测试发射器可分开选。捕获成功后可试发并保存，随后在同一分组继续学习。分组可重命名、复制、删除、折叠及单独导入导出。指令可跨组移动、复制、重命名或重新学习。完整显示名称为 `组名.功能名`。共享指令可发往任何兼容发射器，各网络使用同一份库。
- **自动化发送**。调用 `ir_studio_v2.send`，传入 `device` 及 `command`。指令可填稳定 ID，也可填 `组名.功能名`。使用稳定 ID 时，改名、移动或重新学习都不会破坏已有引用。设备 ID 在设备页可见，指令 ID 位于导出 JSON 的 `commands` 对象键。
- **红外码库**。按设备类型、品牌、设备型号或上游提供的遥控器型号搜索。空调码库按需保存，断网后可继续控制。可更新已下载的 SmartIR 码库，也可本地导入 SmartIR JSON、Flipper `.ir` 和 IR Studio 导出文件。通用码库导入后自动生成共享分组。
- **自动匹配**。空调先采集关机键，通用遥控器可从电源键开始。可以添加同一遥控器的其他按键。候选项须经过实际发射器测试并由用户确认响应后，才能通过匹配流程创建虚拟空调或导入遥控器。查不到时可按品牌或型号手动选有码的档案。
- **虚拟设备**。支持空调、窗帘与百叶窗、风扇、照明、电视或其他媒体播放器、开关、按钮、遥控器与自定义遥控器。创建时必须选择一台发射器。编辑时可更换发射器并保留实体 ID。操作只发往指定设备，指定设备离线时实体不可用。多个虚拟设备可以复用同一共享分组，并可各自绑定不同发射器。
- **功能映射**。普通动作在向导中选择。如需增加自定义动作，可输入 `button:名称` 生成 HA 按钮，`speed:50` 表示风扇 50% 档，`brightness:50` 表示灯光 50% 档，`source:HDMI` 表示媒体输入。虚拟遥控器可以按名称调用任意映射或所选分组中的指令。
- **HomeKit**。通过 HA 的 **HomeKit Bridge** 选中所需实体再配对。支持范围取决于 HA 原生实体及其映射功能。红外设备状态为推定状态，空调设定温度对齐到码库里的实际档位。

## Beta.4 的日常操作

- **完整备份与恢复**。打开 **IR Studio 2.0 → 设置 → 下载完整备份**。该文件包括分组、指令、码库、虚拟设备和发射器绑定。选择 **从备份恢复** 后先查看新增记录、冲突及缺失发射器，再确认。恢复只补入缺失记录，冲突时整批拒绝。缺失发射器对应实体不可用，重新连接或编辑绑定后可使用。文件支持 16 MiB 压缩上传和 128 MiB 解压内容。HA 实体注册表自定义、自动化和 HomeKit 配对由 HA 系统备份管理。原有按组导入导出仍可使用。
- **发送诊断**。面板显示已提交的发射器、Zigbee2MQTT 网络和 MQTT 主题，设备页可查看该发射器的最近发送结果。实际家电响应需要确认。
- **更换发射器**。保存新绑定后，正在运行的遥控器序列会取消尚未发出的指令，已经提交到 MQTT 的指令无法撤回。新操作只走新绑定，实体 ID 保持不变。
- **匹配与预设**。匹配页区分短信号、下载失败和无匹配，候选档案短期缓存供试发复用。虚拟设备向导提供风速、亮度、媒体输入和 HA 按钮预设，各映射可逐项试发。

## 从 Beta.2 升级

直接升级同一集成 `ir_studio_v2`。升级时会给原有分组分配稳定 ID，保留原有指令 ID、虚拟实体及发射器配置。Beta.2 允许同组出现重复名称，升级时会为后续同名项追加序号，从而保留所有指令。升级前可在 Beta.2 面板导出备份。新版仍支持导入 Beta.2 导出的 JSON。

## 卸载

如需留存指令，先从面板导出。前往 **设置 → 设备与服务**，删除 **IR Studio 2.0** 配置条目。HA 会清理该条目的设备和实体，集成会删除 `.storage/ir_studio_v2.library`。随后删除 `custom_components/ir_studio_v2` 并重启 HA。

旧版与新版分别拥有集成域、安装目录、设备标识和存储。新版安装包只包含 `custom_components/ir_studio_v2` 及项目说明。

## 参考

- [源码研究与实现决策](docs/research.md)
- [测试记录及复现方法](docs/testing.md)
- [Beta.3 开发进度与码库来源](docs/beta3.md)
- [SmartIR 代码数据与许可证](custom_components/ir_studio_v2/catalog/NOTICE.md)
