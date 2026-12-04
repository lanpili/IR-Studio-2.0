# 参考研究

## OtterIR

审阅的源码版本为 `fd1d545f65310b843c5642f364a3a223c43eb82b`。根目录为 MIT 许可证，版权归 sdotter（2026）。复制软件代码的全部或实质部分时须保留版权和许可声明。本项目独立实现，使用 OtterIR 验证工作流程和跨层接口。 [固定源码版本](https://github.com/sdotter/OtterIR/tree/fd1d545f65310b843c5642f364a3a223c43eb82b) · [MIT 许可证](https://github.com/sdotter/OtterIR/blob/fd1d545f65310b843c5642f364a3a223c43eb82b/LICENSE)

| 范围 | 查阅结果 | IR Studio 2.0 的实现 |
| --- | --- | --- |
| 架构与配置 | 配置流创建单条目。主模块集中管理 MQTT 订阅、服务、存储及 dispatcher。清单声明 MQTT 与 HTTP，运行时探测 Infrared 是否存在。 | 配置流创建单条目。明确依赖 HA Infrared、MQTT、Frontend 与 WebSocket。运行状态放在 `ConfigEntry.runtime_data`。 |
| 设备发现 | 订阅一个预设或手配的基础主题下的设备清单和状态，并从指定 HA MQTT discovery 前缀补充设备。模型白名单和 expose 字段判断混用，部分匹配基于字符串。在状态主题中排除带有斜杠的设备名。 | 使用所有层级下的 Zigbee2MQTT 清单，按结构化 expose 属性与读写标志判断。主题前缀和 IEEE 地址组成稳定身份，发送路由使用最新友好名称。 |
| 学习 | 向设备 `/set` 发送学习开关，监听 `learned_ir_code`，将最近学习状态写入文件并通过 dispatcher 推送给 sensor 和 event。相同信号使用时间窗口去重。 | 学习使用有超时和取消的会话。拒绝保留消息回放，只在活动会话中保存待确认信号。支持原生 timings 和旧式 Tuya 数据。 |
| 发送 | 自定义服务与早期 Infrared emitter 都将信号转换成 Zigbee2MQTT 的 `ir_code_to_send`，重复发送通过循环发布实现。 | 共享指令、虚拟设备通过 HA 原生 `async_send_command` 发送，以设备能力选择时序对象或 Tuya 数据。 |
| 指令库 | 同时维护共享与设备专属指令、目录索引及面板运行参数。智能空调 JSON 被扁平化为一组普通指令。支持区域内路径、远程文件、GitHub、CSV、TSV 和 Flipper 数据。存储加载会在多个历史格式中选择候选。 | 共享指令与结构化空调码库用单个 HA Store 保存，导入在提交前整体验证。空调保持完整状态矩阵，文件直接从客户端上传。 |
| 注册与删除 | 设备、多个实体及配置以友好名称为键。共享指令逐个映射到各发射器的按钮实体，另有独立的 ID 改写及清理逻辑，缺少原生设备删除钩子。 | 一个物理设备注册发射器和接收器。使用 HA 设备注册表删除钩子，并持久化删除标记，面板可重新添加。自动化使用一个共享指令发送服务。 |
| 前端 | 通过 HA 注册管理面板与静态 JS/CSS，基于自定义元素和 WebSocket 获取快照。学习期间轮询，手动恢复焦点并按路由清理资源。管理面板本身限制管理员，部分自定义 WebSocket 处理器缺少独立管理员检查。 | 本地 JS/CSS 面板，四语资源，订阅状态变化，逐区更新表单和列表。WebSocket、服务分别使用 HA 权限检查。 |

可核对的源码入口包括 `__init__.py`、`config_flow.py`、`device_registry.py`、`infrared.py`、`ir_entity.py`、`mqtt_helpers.py`、`library.py`、`button.py`、`event.py`、`sensor.py`、`text.py`、`entity_ids.py`、`list_import.py`、`flipper_catalog.py`、`ws_api.py`、`frontend.py` 及 `frontend/`。 [集成源码目录](https://github.com/sdotter/OtterIR/tree/fd1d545f65310b843c5642f364a3a223c43eb82b/custom_components/zigbee2otterir)

## Home Assistant Core 2026.12.0

- 实际检出的发布版本提交为 `7574142344f54a1d052918c7ecb7c5172f2a7dcb`。原生 Infrared 区分 `InfraredEmitterEntity` 和 `InfraredReceiverEntity`。HA 原生 helper 处理实体解析与发送状态更新。接收器分发带调制频率的有符号微秒时序。旧 `InfraredEntity` 是已弃用的发射器别名。 [Infrared 实体](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/infrared/entity.py) · [原生收发接口](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/infrared/helpers.py)
- MQTT Infrared 支持 YAML 及 MQTT Discovery 的 emitter/receiver。Emitter 将 `timings`、`modulation` 和 `repeat_count` 传给模板或 JSON。Receiver 用模板抽取信号并过滤保留消息。启动 Tuya 学习由 Zigbee2MQTT 的学习开关负责。 [MQTT Infrared 源码](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/mqtt/infrared.py) · [MQTT Infrared 文档](https://www.home-assistant.io/integrations/infrared.mqtt/)
- 较新的 Zigbee2MQTT 转换器公开 `ir_emitter`、`learned_ir_timings`。旧式设备使用 `ir_code_to_send`、`learned_ir_code`。项目使用这些实际能力及 HA 自带 MQTT 客户端。由 Zigbee2MQTT 自带 MQTT Discovery 注册的红外实体可并存，IR Studio 通过自身设备注册表条目提供独立的删除与重加。 [Zigbee2MQTT 转换器](https://github.com/Koenkk/zigbee-herdsman-converters/blob/master/src/lib/zosung.ts)
- HomeKit Bridge 根据 `climate` 和 `cover` 的设备类型及功能位建立配件。原生窗帘使用打开、关闭和可选停止能力，以基本窗帘配件桥接。 [HomeKit 配件映射](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/homekit/accessories.py)
