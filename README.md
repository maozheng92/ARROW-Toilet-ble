# ARROW Toilet BLE

非官方 Home Assistant 集成，通过蓝牙本地控制箭牌智能马桶。协议来自本仓库 `app/` 目录中的「箭牌智联」微信小程序包，不依赖箭牌云端账号。集成图标使用该小程序的头像，放在 `custom_components/arrow_toilet/brand/`。Home Assistant 2026.3 及以上会在集成页面显示这个图标。

本项目与箭牌家居集团股份有限公司无隶属或授权关系。「箭牌」「ARROW」商标归权利人所有。

## 功能

- 蓝牙自动发现广播名以 `ARROW_` 开头的马桶，也支持手动填写地址
- 支持本机蓝牙适配器和可主动连接的 ESPHome 蓝牙代理
- 大冲、小冲、静音冲、臀洗、妇洗、一键臀洗、一键妇洗、按摩臀洗、SPA妇洗、助便畅洗、烘干、停止
- `ARROW_AKB1132-P` 不显示脉冲清洗、脉冲频率、SPA妇洗、按摩臀洗和助便畅洗。升级后会移除这些型号上已经创建的对应实体。
- 开盖、关盖、开圈、关圈、喷枪清洁
- 水温、座温、风温、水压、喷嘴位置、烘干风速、臀洗时长、妇洗时长、摆动幅度、脉冲频率。AKB1132-P 不显示脉冲频率。
- 泡沫盾开关，以及泡沫盾浓度、触发方式
- 夜灯、氛围灯、智慧清洁、电解水、自动泡沫盾、水温智慧温感、座温智慧温感、移动清洗、冷热交替、脉冲清洗开关。AKB1132-P 不显示脉冲清洗。
- 着座、盖板、座圈、清洗/烘干/泡沫盾状态、故障和电控版本
- 默认空闲 60 秒后断开蓝牙，方便手机小程序继续使用

## 安装

1. 把 `custom_components/arrow_toilet` 复制到 Home Assistant 配置目录的 `custom_components/`。
2. 重启 Home Assistant。
3. 打开 **设置 → 设备与服务 → 添加集成**，搜索 `ARROW Toilet BLE`。
4. 先关闭手机上的箭牌智联小程序蓝牙连接，再添加马桶。

也可以把本仓库作为 HACS 自定义集成仓库添加。

## 使用注意

- 马桶 BLE 通常只允许一个连接。小程序占用时，HA 无法控制。
- 握手密钥依赖广播名。如果手动添加，请填写设备广播名，例如 `ARROW_AD817Q-1`。
- 若日志出现 GATT 服务未找到或配对超时，先断开小程序蓝牙，并确认 Home Assistant 能看到该马桶的广播名。0.1.3 会同时识别“载荷长度”和“整包长度”两种回包。
- 档位按设备回读的原始档位显示，不同型号的最高档可能不同。
- 清洗、烘干类动作通常需要着座后才会执行，这与小程序行为一致。

## 协议

还原后的帧格式见 [docs/PROTOCOL.md](docs/PROTOCOL.md)。

## 开发测试

```bash
python3 -m pip install cryptography pytest
python3 -m pytest tests/test_protocol.py tests/test_gatt.py tests/test_capabilities.py
```
