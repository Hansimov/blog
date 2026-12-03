# Ubuntu 设置 GPU 风扇速度

## 查看所有风扇相关设置

```sh
DISPLAY=:0 nvidia-settings -q all | grep -i fan
```

<details>
<summary>输出形如：</summary>

```sh
  Attribute 'GPUFanControlState' (xeon:0[gpu:0]): 1.
    'GPUFanControlState' is a boolean attribute; valid values are: 1 (on/true) and 0 (off/false).
    'GPUFanControlState' can use the following target types: GPU.
  Attribute 'GPUFanControlState' (xeon:0[gpu:1]): 1.                                                                                                                            [55/4124]
    ... (同上)
Attributes queryable via xeon:0[fan:0]:
  Attribute 'GPUTargetFanSpeed' (xeon:0[fan:0]): 30.
    The valid values for 'GPUTargetFanSpeed' are in the range 0 - 100 (inclusive).
    'GPUTargetFanSpeed' can use the following target types: Fan.
  Attribute 'GPUCurrentFanSpeed' (xeon:0[fan:0]): 30.
    The valid values for 'GPUCurrentFanSpeed' are in the range 0 - 100 (inclusive).
    'GPUCurrentFanSpeed' is a read-only attribute.
    'GPUCurrentFanSpeed' can use the following target types: Fan.
  Attribute 'GPUCurrentFanSpeedRPM' (xeon:0[fan:0]): 1998.
    'GPUCurrentFanSpeedRPM' is an integer attribute.
    'GPUCurrentFanSpeedRPM' is a read-only attribute.
    'GPUCurrentFanSpeedRPM' can use the following target types: Fan.
  Attribute 'GPUFanControlType' (xeon:0[fan:0]): 2.
    'GPUFanControlType' is an integer attribute.
    'GPUFanControlType' is a read-only attribute.
    'GPUFanControlType' can use the following target types: Fan.
  Attribute 'GPUFanTarget' (xeon:0[fan:0]): 0x00000007.
    'GPUFanTarget' is a bitmask attribute.
    'GPUFanTarget' is a read-only attribute.
    'GPUFanTarget' can use the following target types: Fan.
Attributes queryable via xeon:0[fan:1]:
  ... (同上)
Attributes queryable via xeon:0[fan:2]:
  Attribute 'GPUTargetFanSpeed' (xeon:0[fan:2]): 30.
    The valid values for 'GPUTargetFanSpeed' are in the range 0 - 100 (inclusive).
    'GPUTargetFanSpeed' can use the following target types: Fan.
  Attribute 'GPUCurrentFanSpeed' (xeon:0[fan:2]): 0.
    The valid values for 'GPUCurrentFanSpeed' are in the range 0 - 100 (inclusive).
    'GPUCurrentFanSpeed' is a read-only attribute.
    'GPUCurrentFanSpeed' can use the following target types: Fan.
  Attribute 'GPUCurrentFanSpeedRPM' (xeon:0[fan:2]): 0.
    'GPUCurrentFanSpeedRPM' is an integer attribute.
    'GPUCurrentFanSpeedRPM' is a read-only attribute.
    'GPUCurrentFanSpeedRPM' can use the following target types: Fan.
  Attribute 'GPUFanControlType' (xeon:0[fan:2]): 2.
    'GPUFanControlType' is an integer attribute.
    'GPUFanControlType' is a read-only attribute.
    'GPUFanControlType' can use the following target types: Fan.
  Attribute 'GPUFanTarget' (xeon:0[fan:2]): 0x00000007.
    'GPUFanTarget' is a bitmask attribute.
    'GPUFanTarget' is a read-only attribute.
    'GPUFanTarget' can use the following target types: Fan.
Attributes queryable via xeon:0[fan:3]:
  ... (同上)
```

</details>

## 查看风扇信息

```sh
DISPLAY=:0 nvidia-settings -q fans
```

输出形如：

```sh
4 Fans on xeon:0
    [0] xeon:0[fan:0] (Fan 0)
      Has the following name:
        FAN-0
    [1] xeon:0[fan:1] (Fan 1)
      Has the following name:
        FAN-1
    [2] xeon:0[fan:2] (Fan 2)
      Has the following name:
        FAN-2
    [3] xeon:0[fan:3] (Fan 3)
      Has the following name:
        FAN-3
```

## 查看 GPU 风扇控制状态

```sh
DISPLAY=:0 nvidia-settings -q GPUFanControlState
```

输出形如：
```sh
  Attribute 'GPUFanControlState' (xeon:0[gpu:0]): 0.
    'GPUFanControlState' is a boolean attribute; valid values are: 1 (on/true) and 0 (off/false).
    'GPUFanControlState' can use the following target types: GPU.
  Attribute 'GPUFanControlState' (xeon:0[gpu:1]): 0.
    'GPUFanControlState' is a boolean attribute; valid values are: 1 (on/true) and 0 (off/false).
    'GPUFanControlState' can use the following target types: GPU.
```

* 这里两张 GPU 都是 `0`，表示风扇控制未开启

## 设置 GPU 风扇控制状态

```sh
DISPLAY=:0 nvidia-settings -a '[gpu:0]/GPUFanControlState=1'
DISPLAY=:0 nvidia-settings -a '[gpu:1]/GPUFanControlState=1'
```

输出形如：

```sh
  Attribute 'GPUFanControlState' (xeon:0[gpu:0]) assigned value 1.
  Attribute 'GPUFanControlState' (xeon:0[gpu:1]) assigned value 1.
```

查看修改是否成功：

```sh
DISPLAY=:0 nvidia-settings -q GPUFanControlState
```

输出形如：

```sh
  Attribute 'GPUFanControlState' (xeon:0[gpu:0]): 1.
    'GPUFanControlState' is a boolean attribute; valid values are: 1 (on/true) and 0 (off/false).
    'GPUFanControlState' can use the following target types: GPU.
  Attribute 'GPUFanControlState' (xeon:0[gpu:1]): 1.
    'GPUFanControlState' is a boolean attribute; valid values are: 1 (on/true) and 0 (off/false).
    'GPUFanControlState' can use the following target types: GPU.
```

* 可以看到两张 GPU 都是 `1`，表示风扇控制已开启


## 查看风扇当前速度

```sh
DISPLAY=:0 nvidia-settings -q '[fan:0]/GPUCurrentFanSpeed'
DISPLAY=:0 nvidia-settings -q '[fan:2]/GPUCurrentFanSpeed'
```

输出形如：

```sh
  Attribute 'GPUCurrentFanSpeed' (xeon:0[fan:0]): 30.
    The valid values for 'GPUCurrentFanSpeed' are in the range 0 - 100 (inclusive).
    'GPUCurrentFanSpeed' is a read-only attribute.
    'GPUCurrentFanSpeed' can use the following target types: Fan.
  Attribute 'GPUCurrentFanSpeed' (xeon:0[fan:2]): 0.
    The valid values for 'GPUCurrentFanSpeed' are in the range 0 - 100 (inclusive).
    'GPUCurrentFanSpeed' is a read-only attribute.
    'GPUCurrentFanSpeed' can use the following target types: Fan.
```

* 第一张 GPU 风扇（fan:0/1）转速为 30%
* 第二张 GPU 风扇（fan:2/3）转速为 0%（未转动）

## 设置风扇目标速度

```sh
DISPLAY=:0 nvidia-settings -a '[fan:0]/GPUTargetFanSpeed=35'
DISPLAY=:0 nvidia-settings -a '[fan:1]/GPUTargetFanSpeed=35'
DISPLAY=:0 nvidia-settings -a '[fan:2]/GPUTargetFanSpeed=30'
DISPLAY=:0 nvidia-settings -a '[fan:3]/GPUTargetFanSpeed=30'
```

输出形如：

```sh
  Attribute 'GPUTargetFanSpeed' (xeon:0[fan:0]) assigned value 35.
  Attribute 'GPUTargetFanSpeed' (xeon:0[fan:1]) assigned value 35.
  Attribute 'GPUTargetFanSpeed' (xeon:0[fan:2]) assigned value 30.
  Attribute 'GPUTargetFanSpeed' (xeon:0[fan:3]) assigned value 30.
```

查看修改是否成功：

```sh
DISPLAY=:0 nvidia-settings -q '[fan:0]/GPUTargetFanSpeed'
DISPLAY=:0 nvidia-settings -q '[fan:2]/GPUTargetFanSpeed'
```

或者直接查看显卡信息：

```sh
nvidia-smi
```

## 一键配置

```sh
cd downloads
wget https://raw.githubusercontent.com/Hansimov/blog/main/docs/notes/scripts/gpu_fan.sh -O gpu_fan.sh
chmod +x gpu_fan.sh
./gpu_fan.sh
```

::: tip See: https://github.com/Hansimov/blog/blob/main/docs/notes/scripts/gpu_fan.sh
:::

<<< @/notes/scripts/gpu_fan.sh


## 常见问题1：无法修改部分属性

::: warning drivers - Unable to Control NVIDIA Fan Speed - Ask Ubuntu
https://askubuntu.com/questions/1411667/unable-to-control-nvidia-fan-speed
:::

### 修改 Xwrapper.config

```sh
sudo nano /etc/X11/Xwrapper.config
```

在 `allowed_users=console` 上面一行添加 `needs_root_rights=yes`：


```sh{15}
# Xwrapper.config (Debian X Window System server wrapper configuration file)
#
# This file was generated by the post-installation script of the
# xserver-xorg-legacy package using values from the debconf database.
#
# See the Xwrapper.config(5) manual page for more information.
#
# This file is automatically updated on upgrades of the xserver-xorg-legacy
# package *only* if it has not been modified since the last upgrade of that
# package.
#
# If you have edited this file but would like it to be automatically updated
# again, run the following command as root:
#   dpkg-reconfigure xserver-xorg-legacy
needs_root_rights=yes
allowed_users=console
```

### 重启 X server

可以直接重启服务器，`sudo reboot`。不过也可以试试单独重启 X server。

查看 X server 服务状态：

```sh
sudo systemctl status display-manager
```

输出形如：

```sh
● gdm.service - GNOME Display Manager
     Loaded: loaded (/lib/systemd/system/gdm.service; static)
     Active: active (running) since Tue 2025-08-26 08:09:03 CST; 36min ago
    Process: 4273 ExecStartPre=/usr/share/gdm/generate-config (code=exited, status=0/SUCCESS)
   Main PID: 4294 (gdm3)
      Tasks: 3 (limit: 629145)
     Memory: 123.7M
        CPU: 4.061s
     CGroup: /system.slice/gdm.service
             └─4294 /usr/sbin/gdm3

8月 26 08:09:02 xeon systemd[1]: Starting GNOME Display Manager...
8月 26 08:09:03 xeon systemd[1]: Started GNOME Display Manager.
8月 26 08:09:04 xeon gdm-autologin][4302]: gkr-pam: no password is available for user
8月 26 08:09:04 xeon gdm-autologin][4302]: pam_unix(gdm-autologin:session): session opened for user asimov(uid=1000) by (uid=0)
8月 26 08:09:04 xeon gdm-autologin][4302]: gkr-pam: gnome-keyring-daemon started properly
```

* 可以看到，X server 使用的是 `gdm3`。

重启 X server：

```sh
sudo systemctl restart gdm3
```

## 常见问题2：4090设置风扇速度有效，3080设置无效

不能只看 `nvidia-smi` 的百分比判断风扇是否停止。部分风扇有零转速模式；改装后的
风扇接线、转速反馈或控制通道也可能不对应实际转速。应区分目标值、反馈值和实际风量，
不能把 `0%` 一律解释为正常零转速，也不能一律解释为风扇损坏。

### 自适应全速策略：隔离单卡不能阻断其他卡

2026-12-03 排查发现，旧 `vgen-gpu-fans.service` 的私有配置仍包含一张已从 VM 隔离的卡。
旧程序对整组 UUID 预检；任一卡返回 `Not Found`，整组风扇写入就被跳过，且服务每 15 秒
重启。故障不是“3080 一定不能设置”，而是该次预检失败阻止了所有健康卡应用策略。

现在使用显式授权的 `all-present + fixed_percent=100` 策略：

- 从 VM 当前 `/proc/driver/nvidia/gpus` 枚举 PCI 地址，不保存固定 UUID / GPU 编号清单。
  拆卡、隔离、重新直通后，下一次扫描自动使用新清单。仅管理 VM 内可见 GPU，不触碰宿主机隔离卡。
- 每卡使用独立 NVML worker；单卡缺失、不支持风扇控制或写入失败不会阻断其余卡。
  每个 worker 最长等待 6 秒，超时卡退避 5 分钟；不复位 GPU，也不改功耗、频率或驱动参数。
- 保留原 service 和不可变发布目录，使用 drop-in 替换入口，取消失败重启循环和
  `RemainAfterExit=yes`。开机执行一次，timer 在前次执行结束约 60 秒后再次应用。
- 设置目标为 100%，分别记录 `target_percent` 与 `reported_percent`。
  改装风扇可能报告 0；不能据此自动降速或宣称物理风扇确实全速旋转。
- 无可见 GPU 或部分设备失败会报告降级 / 非零返回，但已成功处理的健康卡保留 100% 目标。
  不会因为检测失败而自动恢复低速。被动散热卡可能没有可控风扇，需要另行验证机箱风道。

相关文件位于 `docs/notes/scripts/pve-vm/`：

| 文件 | VM 安装位置 |
| --- | --- |
| `gpu_fan_policy.py` | `/usr/local/sbin/gpu-fan-policy`，模式 `0755` |
| `gpu-fan-policy.example.json` | `/etc/vgen/gpu-fans.json`，root 所有，模式 `0600` |
| `vgen-gpu-fans-adaptive.conf` | `/etc/systemd/system/vgen-gpu-fans.service.d/90-adaptive-policy.conf` |
| `vgen-gpu-fans.timer` | `/etc/systemd/system/vgen-gpu-fans.timer` |

安装前需备份旧私有配置、现有 unit/drop-in，并核对 NVML 支持。示例 drop-in 假定已有
`vgen-gpu-fans.service`，不能直接用于没有该基础 unit 的主机。配置会将**所有当前及以后
加入 VM 的 GPU**视为全速目标；只有明确接受这个策略时才能启用。

```sh
# 只读预览，不调用 NVML、不写风扇
gpu-fan-policy --config /etc/vgen/gpu-fans.json --dry-run

# 安装并审核文件后启用（只操作风扇服务，不重启 VM）
systemctl daemon-reload
systemd-analyze verify vgen-gpu-fans.service vgen-gpu-fans.timer
systemctl enable vgen-gpu-fans.service vgen-gpu-fans.timer
systemctl restart vgen-gpu-fans.service
systemctl start vgen-gpu-fans.timer

# 只读检查目标；不写风扇或状态文件
gpu-fan-policy --config /etc/vgen/gpu-fans.json --check
systemctl list-timers vgen-gpu-fans.timer
journalctl -u vgen-gpu-fans.service -n 20 --no-pager
```

正常完成后 service 为 `inactive (dead)`，应检查 `Result=success` 和 timer，而不是添加
`RemainAfterExit=yes`。状态文件 `/run/gpu-fan-policy.json` 为私有运行态数据，不提交仓库。

本次在线部署验证：4 张 GPU、8 个控制通道均读回 100% 目标；定时执行成功、重启计数归零，
部署本身未重启 VM。随后另经授权完成普通 PVE 重启和脚本启动 VM，确认风扇开机及定时策略
自动生效。实际重新插拔仍未测试。机箱外接调速风扇不一定连接
GPU 控制器，**不能认为这份脚本同时控制了外部风扇或替代原厂风道**。

回滚时先停用新增 timer、备份并移走 drop-in，再恢复审核过的旧配置和基础 service 入口。
恢复前必须把静态 UUID 清单与当前卡核对，不能原样恢复包含已隔离 GPU 的旧清单。
回滚文件不会主动降低风扇速度；恢复 BIOS 自动风扇控制属于另一项操作，不能通过重启 GPU
或重载 NVIDIA 驱动来“顺手”完成。

离线测试使用模拟 NVML，不接触真实 GPU：

```sh
python3 -m unittest discover -s docs/notes/scripts/pve-vm/tests -p 'test_gpu_fan_policy.py' -v
```

参考：[NVML 风扇控制接口](https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceCommands.html)、
[NVIDIA-SMI 的风扇及限频指标](https://docs.nvidia.com/deploy/nvidia-smi/index.html)。
