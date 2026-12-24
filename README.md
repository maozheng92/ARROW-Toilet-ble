# ARROW Toilet BLE

非官方 Home Assistant 集成，通过蓝牙本地控制箭牌智能马桶。协议来自本仓库 `app/` 目录中的「箭牌智联」微信小程序包，不依赖箭牌云端账号。

本项目与箭牌家居集团股份有限公司无隶属或授权关系。「箭牌」「ARROW」商标归权利人所有。

## 功能

- 蓝牙自动发现广播名以 `ARROW_` 开头的马桶，也支持手动填写地址
- 支持本机蓝牙适配器和可主动连接的 ESPHome 蓝牙代理
- 大冲、小冲、静音冲、臀洗、妇洗、烘干、停止
- 开盖、关盖、开圈、关圈、泡沫盾、喷枪清洁
- 水温、座温、风温、水压、喷嘴位置、烘干风速档位
- 夜灯、氛围灯、智慧清洁、电解水开关
- 着座、盖板、座圈、清洗/烘干状态、故障和电控版本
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
- 档位按设备回读的原始档位显示，不同型号的最高档可能不同。
- 清洗、烘干类动作通常需要着座后才会执行，这与小程序行为一致。

## 协议

还原后的帧格式见 [docs/PROTOCOL.md](docs/PROTOCOL.md)。

## 开发测试

```bash
python3 -m pip install cryptography pytest
python3 -m pytest tests/test_protocol.py
```
