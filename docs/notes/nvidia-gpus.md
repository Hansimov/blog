# 查看 NVIDIA 显卡状态

## 查看显卡设备

```sh
lspci -nn | grep -E "VGA|3D|Display"
```

```
00:01.0 VGA compatible controller [0300]: Device [1234:1111] (rev 02)
01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
02:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
03:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
04:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev ff)
05:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
06:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
07:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
08:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
```

## 列出 PCI 总线 ID

```sh
lspci -Dnnd 10de: | grep -E "0300|0302" | awk '{print $1}' | sort
```

```sh
0000:01:00.0
0000:02:00.0
0000:03:00.0
0000:04:00.0
0000:05:00.0
0000:06:00.0
0000:07:00.0
0000:08:00.0
```

## 列出 NVIDIA GPU

```sh
nvidia-smi --query-gpu=index,pci.bus_id,name --format=csv,noheader | sort
```
```sh
Unable to determine the device handle for GPU3: 0000:04:00.0: Unknown Error
0, 00000000:01:00.0, NVIDIA GeForce RTX 3080
1, 00000000:02:00.0, NVIDIA GeForce RTX 3080
2, 00000000:03:00.0, NVIDIA GeForce RTX 3080
#  Missing :04:00.0
4, 00000000:05:00.0, NVIDIA GeForce RTX 3080
5, 00000000:06:00.0, NVIDIA GeForce RTX 3080
6, 00000000:07:00.0, NVIDIA GeForce RTX 3080
7, 00000000:08:00.0, NVIDIA GeForce RTX 3080
```

对比 `lspci` 和 `nvidia-smi` 的结果，可以看到掉卡的是 `0000:04:00.0`。

## 查看显卡详情

异常卡的信息：

```sh
sudo lspci -vvv -s 0000:04:00.0 | egrep -i "Physical Slot|LnkSta|LnkCap|Kernel driver|Subsystem"
```

```sh{4,5}
Subsystem: NVIDIA Corporation GA102 [GeForce RTX 3080 20GB]
Physical Slot: 0-6
        LnkCap: Port #0, Speed 16GT/s, Width x16, ASPM L0s L1, Exit Latency L0s <512ns, L1 <4us
        LnkSta: Speed 2.5GT/s (downgraded), Width x4 (downgraded)
        LnkCap2: Supported Link Speeds: 2.5-16GT/s, Crosslink- Retimer+ 2Retimers+ DRS-
        LnkSta2: Current De-emphasis Level: -6dB, EqualizationComplete- EqualizationPhase1-
Kernel driver in use: nvidia
```
```sh
# 或者只有一行
Kernel driver in use: nvidia
```

<details open><summary>查看正常卡的信息</summary>

```sh
sudo lspci -vvv -s 0000:05:00.0 | egrep -i "Physical Slot|LnkSta|LnkCap|Kernel driver|Subsystem"
```
```sh{4,5}
Subsystem: NVIDIA Corporation GA102 [GeForce RTX 3080 20GB]
Physical Slot: 0-5
        LnkCap: Port #0, Speed 8GT/s, Width x16, ASPM L0s L1, Exit Latency L0s <512ns, L1 <4us
        LnkSta: Speed 2.5GT/s (downgraded), Width x16 (ok)
        LnkCap2: Supported Link Speeds: 2.5-16GT/s, Crosslink- Retimer+ 2Retimers+ DRS-
        LnkSta2: Current De-emphasis Level: -6dB, EqualizationComplete+ EqualizationPhase1+
Kernel driver in use: nvidia
```

</details>

## 查看绑定驱动

```sh
sudo lspci -nnk -s 0000:04:00.0
```
```sh
04:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3080] [10de:2206] (rev a1)
        Subsystem: NVIDIA Corporation GA102 [GeForce RTX 3080 20GB] [10de:146d]
        Kernel driver in use: nvidia
        Kernel modules: nvidiafb, nouveau, nvidia_drm, nvidia
```

## 在 PVE 中查看 VM 状态

### 列出 VM

```sh
qm list
```
```sh
VMID   NAME      STATUS    MEM(MB)   BOOTDISK(GB)   PID
 101   AI-122    running   94208          2048.00   3544
 301   win10     stopped   65536           500.00   0
```

### 停止 VM

```sh
qm stop 101
```

### 启动 VM

```sh
qm start 101
```

## 在 PVE 中查看 VM GPU 状态

### 列出 Slot 映射

```sh
dmidecode -t slot | awk -F': ' ' /Designation:/ {d=$2} /Bus Address:/ {print $2 "\t" d} ' | sort
```
```sh
0000:00:1c.0    PCH  Slot7 PCI-E 3.0 X4
0000:1a:00.0    CPU1 Slot10 PCI-E 3.0 X16
0000:1b:00.0    CPU1 Slot11 PCI-E 3.0 X16
0000:3d:00.0    CPU1 Slot8 PCI-E 3.0 X16
0000:3e:00.0    CPU1 Slot9 PCI-E 3.0 X16
0000:5d:00.0    CPU1 Slot6 PCI-E 3.0 X8
0000:88:00.0    CPU2 Slot1 PCI-E 3.0 X16
0000:89:00.0    CPU2 Slot2 PCI-E 3.0 X16
0000:b1:00.0    CPU2 Slot3 PCI-E 3.0 X16
0000:b2:00.0    CPU2 Slot4 PCI-E 3.0 X16
0000:d7:02.0    CPU2 Slot5 PCI-E 3.0 X8
```

![4029GP-PCIE-SLOTS](../images/4029gp-pcie-slots.png)

图中从左到右分别为：
- 4x: `SLOT 1/2/3/4 (3.0x16)`
- 2x: `SLOT 5/6 (3.0x8)`
- 1x: `SLOT 7 (3.0x4)`
- 4x: `SLOT 8/9/10/11 (3.0x16)`

### SLOT 和 GPU 对应关系

一般显卡都插在 `SLOT 1/2/3/4` 和 `SLOT 8/9/10/11` 的 `3.0x16` 插槽上。
那么 8 张显卡的 PCIe BDF 和 SLOT 对应关系为：

```sh
    PCIe BDF       SLOT ID   GPU ID
--  ------------   -------   ------
 1  0000:88:00.0   SLOT  1   GPU 0
 2  0000:89:00.0   SLOT  2   GPU 1
 3  0000:b1:00.0   SLOT  3   GPU 2
 4  0000:b2:00.0   SLOT  4   GPU 3
 5  0000:3d:00.0   SLOT  8   GPU 4
 6  0000:3e:00.0   SLOT  9   GPU 5
 7  0000:1a:00.0   SLOT 10   GPU 6
 8  0000:1b:00.0   SLOT 11   GPU 7
```

### 列出 NVIDIA GPU 的 BDF

```sh
lspci -D | awk '/NVIDIA Corporation/ && /(VGA compatible controller|3D controller)/{print $1}'
```
```sh
0000:1a:00.0
0000:1b:00.0
0000:3d:00.0
0000:3e:00.0
0000:88:00.0
0000:89:00.0
0000:b1:00.0
0000:b2:00.0
```

### 查看直通 PCI 设备

```sh
qm config 101 | grep -E '^hostpci'
```

<details open>

```sh
hostpci0: 0000:3d:00,pcie=1
hostpci1: 0000:3e:00,pcie=1
hostpci2: 0000:1a:00,pcie=1
hostpci3: 0000:1b:00,pcie=1
hostpci4: 0000:b1:00,pcie=1
hostpci5: 0000:b2:00,pcie=1
hostpci6: 0000:89:00,pcie=1
hostpci7: 0000:88:00,pcie=1
```
</details>

`hostpciN` 是 PVE 配置键，也是 QEMU 设备 ID 的一部分；它不是 NVIDIA 的
GPU index，也不是稳定的 VM PCI 总线号。

注意：`hostpci` 被压缩或重排后，QEMU 会重新分配 PCIe root port 和 VM 内的
bus number。<m>不能用 `hostpciN` 的数字推算 VM 中的 `0000:BB:DD.F`</m>，也不能
复用上一次启动时记录的映射。运行中的 VM 必须以 QEMU `info pci` 为准。

### 查看设备映射

```sh
qm showcmd 101 --pretty | egrep -n "vfio-pci|hostpci" -n
```

<details>

```sh
28:  -device 'vfio-pci,host=0000:3d:00.0,id=hostpci0.0,bus=ich9-pcie-port-1,addr=0x0.0,multifunction=on' \
29:  -device 'vfio-pci,host=0000:3d:00.1,id=hostpci0.1,bus=ich9-pcie-port-1,addr=0x0.1' \
30:  -device 'vfio-pci,host=0000:3e:00.0,id=hostpci1.0,bus=ich9-pcie-port-2,addr=0x0.0,multifunction=on' \
31:  -device 'vfio-pci,host=0000:3e:00.1,id=hostpci1.1,bus=ich9-pcie-port-2,addr=0x0.1' \
32:  -device 'vfio-pci,host=0000:1a:00.0,id=hostpci2.0,bus=ich9-pcie-port-3,addr=0x0.0,multifunction=on' \
33:  -device 'vfio-pci,host=0000:1a:00.1,id=hostpci2.1,bus=ich9-pcie-port-3,addr=0x0.1' \
34:  -device 'vfio-pci,host=0000:1b:00.0,id=hostpci3.0,bus=ich9-pcie-port-4,addr=0x0.0,multifunction=on' \
35:  -device 'vfio-pci,host=0000:1b:00.1,id=hostpci3.1,bus=ich9-pcie-port-4,addr=0x0.1' \
37:  -device 'vfio-pci,host=0000:b1:00.0,id=hostpci4.0,bus=ich9-pcie-port-5,addr=0x0.0,multifunction=on' \
38:  -device 'vfio-pci,host=0000:b1:00.1,id=hostpci4.1,bus=ich9-pcie-port-5,addr=0x0.1' \
40:  -device 'vfio-pci,host=0000:b2:00.0,id=hostpci5.0,bus=ich9-pcie-port-6,addr=0x0.0,multifunction=on' \
41:  -device 'vfio-pci,host=0000:b2:00.1,id=hostpci5.1,bus=ich9-pcie-port-6,addr=0x0.1' \
43:  -device 'vfio-pci,host=0000:89:00.0,id=hostpci6.0,bus=ich9-pcie-port-7,addr=0x0.0,multifunction=on' \
44:  -device 'vfio-pci,host=0000:89:00.1,id=hostpci6.1,bus=ich9-pcie-port-7,addr=0x0.1' \
46:  -device 'vfio-pci,host=0000:88:00.0,id=hostpci7.0,bus=ich9-pcie-port-8,addr=0x0.0,multifunction=on' \
47:  -device 'vfio-pci,host=0000:88:00.1,id=hostpci7.1,bus=ich9-pcie-port-8,addr=0x0.1' \
```
</details>

`qm showcmd` 展示的是按当前配置生成的启动命令。排查已经运行的 VM 时，应读取
QEMU 的实时拓扑：

```sh
pvesh create /nodes/$(hostname)/qemu/101/monitor --command 'info pci'
```

### 查看内核日志

```sh
journalctl -k -b | egrep -i "vfio|D3cold|D3hot|device inaccessible|pcieport|retraining|AER|NVRM|Xid" | tail -n 300
```

<details>

```sh
Jan 15 01:48:25 pve kernel: vfio-pci 0000:89:00.1: resetting
Jan 15 01:48:25 pve kernel: vfio-pci 0000:89:00.0: reset done
Jan 15 01:48:25 pve kernel: vfio-pci 0000:89:00.1: reset done
Jan 15 01:48:25 pve kernel: vfio-pci 0000:88:00.0: Unable to change power state from D3cold to D0, device inaccessible
Jan 15 01:48:26 pve kernel: vfio-pci 0000:88:00.0: timed out waiting for pending transaction; performing function level reset anyway
Jan 15 01:48:26 pve kernel: vfio-pci 0000:88:00.1: Unable to change power state from D3cold to D0, device inaccessible
Jan 15 01:48:26 pve kernel: vfio-pci 0000:88:00.0: resetting
Jan 15 01:48:26 pve kernel: vfio-pci 0000:88:00.0: Unable to change power state from D3cold to D0, device inaccessible
Jan 15 01:48:26 pve kernel: vfio-pci 0000:88:00.1: resetting
Jan 15 01:48:26 pve kernel: vfio-pci 0000:88:00.1: Unable to change power state from D3cold to D0, device inaccessible
Jan 15 01:48:27 pve kernel: pcieport 0000:87:08.0: Data Link Layer Link Active not set in 100 msec
Jan 15 01:48:27 pve kernel: vfio-pci 0000:88:00.0: reset done
Jan 15 01:48:27 pve kernel: vfio-pci 0000:88:00.1: reset done
Jan 15 01:48:27 pve kernel: vfio-pci 0000:88:00.1: Unable to change power state from D3cold to D0, device inaccessible
Jan 15 01:48:27 pve kernel: vfio-pci 0000:88:00.0: Unable to change power state from D3cold to D0, device inaccessible
```

</details>

## 排查正在运行的直通 GPU 掉卡

### 先在 VM 内保留故障现场

不要先重启 VM。先找出发生 Xid 79 的 VM BDF，并检查该端点是否已经变成
`rev ff`：

```sh
nvidia-smi

for f in /proc/driver/nvidia/gpus/*/information; do
  index=$(awk -F: '/Device Minor:/ {gsub(/[[:space:]]/, "", $2); print $2}' "$f")
  nvidia-smi -i "$index" \
    --query-gpu=index,name,pci.bus_id,temperature.gpu,pstate,power.draw \
    --format=csv,noheader
  echo "index=$index rc=$?"
done

lspci -Dnn | grep -i NVIDIA
journalctl -k -b -o short-iso --no-pager \
  | grep -Ei 'NVRM: Xid|fallen off the bus|PCIe Bus Error'
```

::: warning
一次掉卡后，整张 `nvidia-smi` 表仍可能返回成功，同时直接漏掉故障行。因此需要
逐 index 检查返回码，并和 `/proc/driver/nvidia/gpus/*/information`、`lspci`
交叉验证。
:::

判断日志时：

- `Xid 79: GPU has fallen off the bus` 所在的 BDF 才是主要故障端点。
- 同一时刻其他 GPU 上的 `Xid 154: Node Reboot Required` 可能只是全局恢复动作，
  不能据此把所有 GPU 都隔离。
- VM 中的 `rev ff` 表示配置空间已经无法读取，是掉卡的强证据。

### 从 VM BDF 映射到宿主机 BDF

使用只读诊断脚本，参数是 VM 内 Xid 79 对应的 BDF：

```sh
/root/diagnose_vm_gpu.sh 101 0000:06:00.0
```

输出形如：

```txt
guest_bdf=0000:06:00.0
qemu_id=hostpci2.0
hostpci_key=hostpci2
host_bdf=0000:3e:00
host_config_vendor=ffff
physical_slot=CPU1 Slot9 PCI-E 3.0 X16
numa_node=0
iommu_group=10
endpoint_health=unresponsive
```

脚本还会打印 sysfs 拓扑和各级上游桥的 `LnkSta`、`DevSta`、`UESta`、
`CESta`。其中最有价值的是故障卡的直接上游端口：

```txt
LnkSta: Speed 5GT/s, Width x0
DevSta: CorrErr+ NonFatalErr+ FatalErr+
UESta: ... SDES+ ...
```

这组状态表示 PLX 下游链路发生 Surprise Down。排查顺序应优先放在对应物理槽位的
显卡供电、PSU 端连接、线缆/转接板、插槽和接触问题，而不是 NVIDIA 驱动。

物理位置优先使用 `dmidecode -t slot` 中与 GPU 端点 `Bus Address` 对应的
`Designation`，例如 `CPU1 Slot11`。上游 root port 的 `Physical Slot: 1`
是桥自身报告的槽号；经过 PLX 后，它不一定就是机箱或主板上标注的 GPU 插槽号，
不能直接把二者等同。更换显卡位置后，BDF 标识的是新位置，历史上的掉卡或温度
记录不能自动归到当前占用该 BDF 的显卡上。

::: tip
`lspci -Dnn -s HOST_BDF` 可能仍显示缓存的型号和 `rev a1`，不能单独证明设备健康。
应读取实时配置空间：

```sh
setpci -s 3e:00.0 VENDOR_ID.w
```

正常 NVIDIA 端点应返回 `10de`；`ffff` 或无响应表示端点已经失联。直通场景下，
PVE 内核日志在故障时段也可能没有 AER 记录，不能用“宿主机日志为空”否定 VM 内
Xid 79、配置空间 `ffff` 和上游 `Width x0/SDES+` 的证据链。
:::

只读诊断脚本：

<<< @/notes/scripts/pve-vm/diagnose_vm_gpu.sh

### 隔离故障卡并安全重启

若隔离后其他 PCIe 分支出现 D3 恢复失败，应区分设备失联与电源管理状态，不要仅根据
一个 QEMU 断言就认定所有显卡损坏。受控重启后的局部运行时 PM 持久策略、适用范围及回滚，
参见 [PVE 的 GPU 分支运行时休眠策略](./pve-ubuntu.md#局部持久禁用-gpu-分支的运行时休眠)。

确认宿主机 BDF 后，先写入持久隔离记录：

```sh
/root/qm_gpus.sh 101 --quarantine 0000:3e:00 \
  --reason 'guest Xid 79; host config ffff; upstream Width x0 and SDES+'
```

优先使用 guest agent 优雅关机，并禁止自动强停：

```sh
qm shutdown 101 --timeout 300 --forceStop 0
```

如果返回 `VM quit/powerdown failed`，只有在 guest agent 已经持续不可用、关机任务
已经退出且 VM 锁没有持有者时，才停止残留 QEMU：

```sh
timeout 10 qm guest cmd 101 ping
fuser /run/lock/qemu-server/lock-101.conf
qm stop 101 --timeout 60 --overrule-shutdown 1
```

`qm stop` 等价于断电，应视为优雅关机失败后的最后手段。VM 停止后再运行：

```sh
/root/start_vm101.sh 101
```

启动脚本支持同时保留多条隔离记录，会重新检测剩余卡、执行联合 VFIO 探测，
并将配置压缩成连续的 `hostpci0..N`。压缩后 VM 内 GPU index 和 PCI bus 会改变，
后续定位必须重新采集实时映射。

### 两次故障记录和新增结论

| 日期 | VM 故障 BDF | 实时 QEMU ID | PVE BDF | 物理槽位 | 直接上游状态 |
| --- | --- | --- | --- | --- | --- |
| 2026-08-14 | `0000:07:00.0` | `hostpci2.0` | `0000:b2:00` | CPU2 Slot4 | `b0:10.0`，`Width x0`、`SDES+` |
| 2026-08-23 | `0000:06:00.0` | `hostpci2.0` | `0000:3e:00` | CPU1 Slot9 | `3c:10.0`，`Width x0`、`SDES+` |

两次事件中的 `hostpci2.0` 实际对应不同显卡，直接证明配置重排后不能复用历史映射。
两张卡又分属不同 CPU/PLX 树，但都在 PLX Port 16 下游突然断链，因此除了各自插槽，
还应检查共用的 PSU、供电分配、同型号线缆/转接板和装配方式。

修复硬件并冷启动 PVE 后，先确认配置空间恢复为 `10de`、上游链路宽度不再是
`x0`。在 VM 停止状态下运行完整恢复验证；脚本只会在生产 VM 成功枚举后清除已
恢复卡的隔离记录：

```sh
/root/start_vm101.sh 101 --revalidate-quarantined
```

### 六卡位置调整后的映射记录（2026-09-05）

移除两张卡并调整位置后，重新扫描、联合 VFIO 验证并启动 VM 101。下表来自
本次运行的 QEMU `info pci` 和 DMI，不是由 `hostpci` 序号推算：

| VM GPU index | VM BDF | PVE 配置键 | PVE BDF | 型号 | DMI 主板槽位 |
| --- | --- | --- | --- | --- | --- |
| 0 | `01:00.0` | `hostpci4` | `88:00.0` | RTX 3080 | CPU2 Slot1 |
| 1 | `02:00.0` | `hostpci5` | `89:00.0` | RTX 3080 | CPU2 Slot2 |
| 2 | `03:00.0` | `hostpci0` | `1b:00.0` | RTX 4090 | CPU1 Slot11 |
| 3 | `04:00.0` | `hostpci1` | `3d:00.0` | RTX 4090 | CPU1 Slot8 |
| 4 | `05:00.0` | `hostpci2` | `3e:00.0` | RTX 3080 | CPU1 Slot9 |
| 5 | `06:00.0` | `hostpci3` | `b2:00.0` | RTX 3080 | CPU2 Slot4 |

旧配置中的 `1a:00`、`b1:00` 已不在当前清单内；`88:00`、`89:00` 在完整验证
和枚举后解除历史隔离。`b2:00` 启动前曾报告链路 `x8`，初始化后恢复到 `x16`，
应使用启动后的实时状态判断。六张卡链路宽度均恢复为 `x16`，空闲后观察到速率
降至 `2.5 GT/s`；判断时应区分宽度和随电源状态变化的速率。空闲温度约 25–29°C，
未观察到本次启动的 Xid 或热降频；这不代替长时间满载散热验证。

2026-09-06 再次读取实时 QEMU 拓扑，上表映射保持不变。GPU5 对应 VM
`06:00.0` → `hostpci3` → PVE `b2:00.0` → **CPU2 Slot4**。此时仅 GPU5 的
热降频累计计数非零：软件热降频约 `200.67 s`，硬件热降频约 `6.84 s`。
检查时它已处于空闲 P8、27–28°C，实时 `SW/HW Thermal Slowdown` 均为
`Not Active`。累计时间证明此前发生过热降频，不代表此刻仍在持续热降频；
应结合实时状态、温度及两次采样间的计数增量判断，不能单凭空闲低频认定。

## 系统性可靠性排查基线（2026-12-03）

### 范围与已确认的改造

本轮先做在线只读排查，没有给生产 VM 加压力、升级驱动/固件、复位 PCIe 或修改 BIOS。
单独获准后修复了 [自适应 GPU 风扇策略](./gpu-fan.md#自适应全速策略隔离单卡不能阻断其他卡)。
原始日志、GPU UUID、FRU 等仅保存于私有诊断目录；公开文档只保留脱敏结论。

用户确认的实际环境不能再按原厂整机假设：

- 使用机箱电源与外接电源混合供电；当前保留的 4090 使用外接电源。其余卡的供电分配、
  电源型号/额定功率、辅助线缆和同步启停方式尚未核实。
- 所有 3080 均扩容到 20GB，两张 4090 均扩容到 48GB，4090 来自不同改装厂商；
  具体 VBIOS 是否修改尚不确定，不能用相同版本字符串证明 ROM 或改装工艺相同。
- 原厂部分风扇已拆除，使用外接调速风扇，并人为调整了风扇告警/开机转速策略。
  告警消失不代表原厂风道、散热冗余和转速监控仍然有效。
- 实际安装 24 条 64GB 内存，其中 P2-DIMMD1/D2 长期不能识别，不是原本空槽。

原厂 [4029GP-TRT 产品资料](https://www.supermicro.com/en/products/system/4U/4029/SYS-4029GP-TRT.php)
描述了 8 个 92mm 风扇、双根 PCIe 架构和带 PMBus 的冗余电源；这些是比较基线，不能代替
当前 OEM/改装机器的实物核对。电源额定输出还取决于输入电压，不能只把铭牌峰值瓦数相加。
禁止带电插拔、混用不同电源的模块化线缆，或者在没有确认接线/供电时序前尝试跨电源组合。

### 实测结果与边界

| 项目 | 本轮证据 | 能说明什么 / 不能说明什么 |
| --- | --- | --- |
| 平台身份 | 主板 `X11DPG-OT-CPU` rev 1.01；DMI/FRU 带 OEM 标识；FRU 产品号对应 4029GP-TRTC | 必须核对实物/OEM 固件来源，不能直接按通用型号刷 BIOS |
| BIOS / 主机软件 | BIOS 4.0，日期 2023-08-15；PVE 9.1.1、内核 6.17.2-1-pve、QEMU 包 10.1.2-3 | 版本是对照测试变量，不是仅凭“较旧”就认定根因 |
| VM 环境 | Ubuntu 22.04.5、内核 6.8.0-149、NVIDIA 580.105.08，GSP 已启用 | 独立保留环境基线；不能在生产机同时更换驱动、GSP 与 CUDA |
| 当前 GPU | 1×4090 + 3×3080；4 卡均可查询，链路宽度 x16；本轮无新 Xid | 只代表该采样窗口，不是长负载稳定性证明；空闲时 Gen1 不等同于断链 |
| 运行时 PM | CPU1 的 8 个已审核 function 保持 `on` / D0；持久服务复核成功 | 是防护措施；宿主重启和 PM 修改同时发生，尚不能分离两者贡献 |
| 热状态 | GPU 核心约 31–40°C；本次启动的 SW/HW thermal slowdown 计数为 0；显存结温均 N/A | 不能排除显存、供电元件、PCIe 交换芯片局部热点 |
| 主板热状态 | 进风约 26°C、PCH 约 77°C，最高 DIMM 约 74°C；均未到该传感器告警阈值 | 改造后需验证持续负载风量，低 GPU 核心温度不能代表整机散热正常 |
| 风扇监控 | FAN1–8 无读数；FAN9/10 约 4700/4500 RPM，下限阈值为 0 | 与用户改造情况一致，不能当作新风扇故障，但监控覆盖不足 |
| 内存容量 | 22×64GB 明确可见；CPU2 的 MC1/Channel0 两个 DIMM 未注册；D1/D2 为 Unknown | 与用户确认的长期缺失吻合，应按同一通道问题调查，不只是两个独立 DIMM |
| ECC / 系统错误 | 4 个 EDAC 控制器已注册，当前 CE/UE 为 0，HardwareCorrupted 为 0 | 不证明未识别的通道正常，也不能排除此前错误；观察期仅从当前开机开始 |
| 电源监控 | 四个内部 PSU 均显示 Presence detected；机箱报告无 Main Power Fault；采样约 506W | 不覆盖未知外接电源，也不能捕捉所有瞬态压降；DCMI 数值不是整套混合供电总功耗 |
| SEL | 初查 512 条、100% 已满、Overflow=true；随后双份归档核验并清空活动区，恢复 0 条 / 10240 字节空闲 | 历史备份保留；没有新 SEL 事件不等于没有新硬件故障，详见下节 |
| 时间基准 | 初查默认工具显示快约 8 小时；Redfish 核对实际偏差仅约 1–2 秒 | 属于本地墙钟与工具时区解释叠加，不是已经确认的 BMC 时钟漂移；未改钟 |
| AER | 16 个 GPU/桥节点有统计文件，采样均为 0 且无增量；启动日志同时显示 firmware-first，`_OSC` 未授予 OS AER 控制 | 不能把零计数作为 PCIe 无错的强证据；不能未经验证就强制 `pcie_ports=native` |

Linux 对 AER 的处理取决于固件通过 `_OSC` 授权；固件与 OS 同时处理可能产生不可预测行为。
参见 [Linux AER 文档](https://docs.kernel.org/PCI/pcieaer-howto.html)。本机 IOMMU 和中断重映射
已有生效证据，不因命令行没有显式 `intel_iommu=on` 就判断其未启用。

当前若干 3080 的 **SW Power Cap** 累计时间非零，但热限频计数为 0；功耗上限触发和热降频
必须分开解释。[NVIDIA-SMI 指标说明](https://docs.nvidia.com/deploy/nvidia-smi/index.html)
也区分软件功耗限制、硬件热限频和外部 Power Brake。不能仅凭这些功耗限制计数诊断 PSU 故障。

### 历史故障必须分型，不能合并成一个根因

| 事件 | 已确认结果 | 尚不能下的结论 |
| --- | --- | --- |
| 2026-08-14 / 08-23 的 3080 | 不同 CPU/PLX 分支出现 `Xid 79`、配置空间 `ffff`、下游 `x0 / SDES+` | 不能只怪一个固定插槽；也不能仅凭 Xid 就断言 PSU、线缆或 GPU 哪个损坏 |
| 2026-09-06 热历史 | 当时 CPU2 Slot4 对应卡有 SW thermal 约 200.67s、HW thermal 约 6.84s 累计值 | 后续换槽换卡后不能把该温度历史自动归给现在占据该槽的卡 |
| 2026-10-31 独立 VM 测试，现已拆除的另一张 4090 | 大显存写读通过，但可在业务逻辑之外复现数值不一致 / GSP 超时 | 不是已修复；也不能据此认定当前保留的 4090 有相同问题 |
| 2026-12-03 CPU2 Slot2 3080 | 运行中 `Xid 79`，实时映射到宿主 `89:00`，上游 `87:10.0` 为 x0 / SDES+，已隔离 | 不应因为重启后重新可见就自动解除隔离 |
| 同日隔离后启动失败 | CPU1 Slot8/9 共享分支出现 D3 恢复失败和 QEMU PCI 中断断言；宿主重启加局部 PM 防护后恢复 | 与原先 Slot2 掉卡是不同阶段的现象，不能直接认定这两张卡也物理损坏 |

10 月独立测试记录值得保留，避免重复得出过强结论：

- 580.105.08 / GSP 开启：8、32、42GiB 显存写读通过；FP32 数值校验出现 14 个不一致，随后
  `Xid 119/154`。核心约 50°C，不足以排除改装显存/供电热点。
- 同驱动关闭 GSP：CUDA 启动出现 `Xid 62`；当时只重启测试 VM，未做显卡冷断电，存在残留状态混杂。
- 580.196.07 / GSP 开启：较轻的 120 秒测试通过 2606 次校验，但更长、更高占空比测试约
  46.62 秒后挂起并出现 `Xid 119/154`。后续显存复测因 fail-fast 没有执行。
- 完整视频生成流程当时没有执行；因此“升级 R580 小版本”或“关闭 GSP”都不是已验证修复。

[NVIDIA Xid 分类](https://docs.nvidia.com/deploy/xid-errors/latest/analyzing-xid-catalog.html)
将 PCIe 不可访问的 Xid 79 与 GSP 错误/超时 119/120 分开处理。一次显存测试通过不能排除
计算、时序、焊接、VRM 或库/驱动交互问题；没有任何一次短测可以替代长期稳定性验证。

### 后续调查顺序与验收条件

1. **恢复可观测性**：保全 SEL 原始与解码日志，核对 BMC 时间，再经确认清理已满日志或设置
   适合的归档策略。为外接电源/调速风扇建立独立监测；暂不把现有告警正常当作硬件健康保证。
2. **现场核对供电与风道**：按卡建立“插槽电源、辅助电源、线缆/转接头、电源型号、交流输入、
   同步启停、散热覆盖”清单，由熟悉服务器电气的人审核。检查连接器变色、松动、接触和局部热点；
   不带电测插拔，不自行混接 PSU 线，不以增加烧机负载代替安全检查。
3. **内存通道交叉对照**：在停机断电窗口，用已知正常、相同规格 DIMM 与 D1/D2 做受控交换，
   先最小化插装并遵循该平台内存布局。故障随 DIMM 走则查 DIMM；固定在 D 通道则进一步检查
   主板插槽/走线、CPU 插座接触/压紧和训练配置。CPU 拆装交由有经验人员；不要一开始就更换多个变量。
4. **单卡最小硬件基线**：固定一张经过验证的卡、一条已确认的供电路径及插槽，先做低风险
   枚举与正确性检查，再逐级增加负载。把卡、供电路径、PCIe 分支一次只换一个变量。
   有条件时加入未扩容的已知正常卡作为对照，避免“全部测试对象都经过改装”。
5. **软件 A/B**：在独立测试 VM 中固定镜像、测试输入与功耗策略，分别比较驱动分支、GSP 和
   CUDA/框架组合。出现故障后先保存现场；需要冷断电时要同时考虑内部与外部供电，但只能按审核过
   的安全启停程序执行。不能让残留 GPU 状态污染下一组试验。
6. **固件 / 虚拟化层**：公开的 [X11DPG-OT-CPU 固件页](https://www.supermicro.com/en/support/resources/downloadcenter/firmware/MBD-X11DPG-OT-CPU/BIOS)
   列有 BIOS 4.7，但本机是带 OEM 标识的整机，需先确认适配、升级路径、设置备份及恢复方案。
   QEMU 上游已有[非法 PCI 中断 pin 的检查](https://github.com/qemu/qemu/blob/master/hw/vfio/pci.c)，
   应审查 PVE 包是否包含相关修复；这只能改善失败处理，不能让失联 GPU 自动恢复。
   不同时刷新 BIOS、升级宿主内核和更换 GPU 驱动。

验收不能只看 `nvidia-smi`：需要稳定 PCI 枚举、正确性校验、显存容量覆盖、真实工作负载、
多轮启动/停止与受控冷启动，并同步记录供电、温度、限频原因、Xid、链路错误及系统内存状态。
期间若出现新的 Xid、计算错误、链路掉线、告警或异常热点，应停止该测试并保存现场，不能靠反复重启
把失败次数隐藏掉。未明确授权前，不在生产 VM 烧机、升级固件或调整电气接线。

### SEL 监控恢复与时间解释纠偏

进一步通过 BMC 的带时区 Redfish `DateTime` / `DateTimeLocalOffset` 核对：BMC 使用
`+08:00`，NTP 已开启；宿主机也已同步 NTP，两者实际相差约 1–2 秒。
该固件返回的原始 SEL 时钟值包含本地墙钟偏移，而默认 `ipmitool 1.8.19` 又按客户端时区格式化，
造成额外 8 小时的显示偏移。**没有回拨 BMC 时间，也没有修改其 NTP 或时区配置。**

`ipmitool -Z` 可以关闭客户端本地转换，但其输出中的 `GMT` 标签不自动证明固件原始值是真正 UTC。
必须先和带时区的 BMC API 及已同步的宿主时钟交叉验证，不能把 Linux 时区直接当作 SEL 编码规则。
参考 [ipmitool 时间格式化实现](https://github.com/ipmitool/ipmitool/blob/master/lib/ipmi_time.c)。
历史记录保留原始时间，不批量改写；本次验证的偏移规则也不能无条件外推到历次 BMC 配置变化之前。

活动 SEL 恢复流程已执行：重新导出 512 条原始记录（8192 字节），确认与服务器旧备份及本地
私有镜像的 SHA-256 完全相同，再执行一次清空。清空后 `Entries=0`、`Percent Used=0%`、
`Free Space=10240 bytes`、`Overflow=false`；PVE 的 boot ID 和 VM PID 均未变化。
清空的是 BMC 当前记录区，不是宿主机 journal，也不是归档。历史记录仍可从双份备份读取；
不将重新注入旧事件当作“回滚”，避免伪造新的硬件事件。

归档进一步解码还发现了此前未展开的热历史：按原始 SEL 墙钟，2026-07-16 有 395 条处理器
`Throttled` 相关记录和 45 条 DIMM 温度阈值记录，**均包含触发和解除，不等于同样数量的独立故障**。
例如 P1-DIMMA1/E1 曾记录 85°C 阈值触发，P1-DIMMC1/B2/F1 曾记录 90°C 阈值触发。
处理器限频不必然等于过热，但这些内存温度记录支持整机热压力曾经存在。它们是历史记录，
不能据此认定当前仍过热，或直接解释本次 GPU 掉卡；需结合当时布局、阈值和时区变更记录。

新增只读工具 `scripts/pve-vm/ipmi_sel_audit.py`，部署为 `/usr/local/sbin/ipmi-sel-audit`。
配套 `ipmi-sel-audit.service` / `.timer` 每约 5 分钟检查容量和规范化后的时钟差：

```sh
# 480 只适用于已验证为本地 UTC+8 编码的这台 BMC；其他主机必须重新校验。
# 标准 UTC 原始时钟应使用 0，不能凭客户端时区猜测。
ipmi-sel-audit --sel-local-offset-minutes 480 --warn-percent 80
systemctl is-enabled ipmi-sel-audit.timer
systemctl list-timers ipmi-sel-audit.timer
journalctl -u ipmi-sel-audit.service -n 20 --no-pager
```

工具仅执行本地 IPMI `Get SEL Info`、`Get SEL Time` 和宿主 NTP 状态查询，不需要网络登录凭据。
容量达到 80%、溢出、时间偏差超过 30 秒或主机时间不同步会返回非零状态。
**不会自动清日志、改时间、注入测试事件、复位 BMC 或重启 VM**；在日志缺失或格式异常时也不会误报健康。
告警目前在本机 systemd/journal 中，尚未接入邮件或手机通知，不能把“有 timer”当成外部告警已送达。

安装时应先审核原始时间基准并备份同名文件，再安装工具和 unit、执行 `systemd-analyze verify`、
`systemctl daemon-reload`、`systemctl enable --now ipmi-sel-audit.timer`。service 为非驻留 oneshot，
成功后显示 inactive 正常。停用只需禁用 timer，不改变 SEL、时钟或 GPU 状态。

### 无现场人员时的远程维护边界

普通宿主机重启可以验证持久服务和 VM 恢复，但不能保证外接电源上的 GPU 真正断电。
没有现场人员时，不进行依赖实物判断的接线变化、CPU 拆装、DIMM 交换、固件刷新或连续强制电源循环。
对 GPU 新故障先保存现场，不能用多次重启掩盖问题。停机重启需提前确认业务中断、独立跳板和 BMC
仍可访问，并在 VM 正常停止后执行；超出已授权的恢复动作时停下请求确认。

后续现场记录至少应包含：

| 对象 | 要记录的内容 |
| --- | --- |
| 每张 GPU | 当次物理槽位、改装来源、插槽与辅助供电来源、线缆/转接头编号、局部风量 |
| 每个电源 | 型号/额定输出、交流输入、供电对象、接地及与其他电源同步启停方式 |
| 外接风扇 | 供电、调速位置、实际转速/风量、覆盖区域、失速如何被发现 |
| D1/D2 交叉检查 | 原 DIMM 标签、已知正常对照 DIMM、只改变的一个变量、POST/EDAC 识别结果 |

这些现场照片、序列号和接线细节留在私有记录，公开文档只保留脱敏的结论和测试步骤。

### 一次授权普通重启的验收结果

在用户明确允许 PVE 停机/重启、但无法现场配合的情况下，执行了一次普通系统重启：
先确认独立跳板与 BMC 可达、其他 VM/容器没有运行，再正常关闭 VM 101；关机成功，没有强停。
备份四卡配置和隔离清单后重启 PVE，没有执行 BMC 强制电源循环或修改 BIOS。

2026-12-04 凌晨（UTC+8）完成检查：

| 验收项 | 结果 |
| --- | --- |
| PVE 启动 | boot ID 已变化；GPU 运行时 PM 服务在本次开机自动成功执行 |
| 直通配置 | 保持 `3d:00 / 3e:00 / 88:00 / b2:00` 四卡、全部 `rombar=0`；隔离清单逐字不变 |
| VM 恢复 | 使用普通安全启动脚本，首次尝试成功；生产启动耗时约 215 秒，没有失败重试 |
| GPU 可用性 | 1×4090 + 3×3080 查询正常，4/4 通过 1MiB 显存读写及微型 CUDA 内核测试；没有新 Xid |
| 风扇持久化 | VM 开机后自动应用；4 卡共 8 个目标均为 100%，timer 后续复核成功，无重启循环 |
| PM 持久化 | 8 个审核节点保持 `power/control=on`，启动与绑定检查正常 |
| SEL | 系统事件记录开关启用；0 条、10KiB 空闲、无溢出，规范化时钟偏差约 1–2 秒 |
| 数据盘 | `/media/data` 正常以读写方式挂载 |
| 系统内存 | 仍只有 22 条 / 1408GiB，CPU2 对应通道未恢复；普通重启未解决该问题 |

保留了原来的 VM 自动启动策略：本次是宿主机恢复后再由安全脚本启动 VM，不等于已经开启
VM 的 `onboot`。BMC 此版本 Redfish 未暴露可检查的 BIOS Attributes，不能仅凭其内存
`Health=OK` 推断实装的 24 条内存均已参与运行。

该验收验证的是持久配置及一次启动周期，不是长时满载、物理插拔、所有电源冷断电或硬件根因验证。
没有现场人员时，后续停留在只读观察及已审核的软件维护，不做猜测性的 BIOS 修改或连续重启。

## 在 PVE 中添加 GPU 设备

### 查看直通的显卡

```sh
lspci -D | awk '/NVIDIA Corporation/ && /(VGA compatible controller|3D controller)/{print $1}'
```

### 删除之前的显卡直通设置

```sh
for i in {0..7}; do qm set 101 -delete hostpci$i; done
```

### 指定显卡组合

下面仅是手动配置示例。发生过隔离或配置压缩后，不要复制历史组合代替实时检查；
优先使用 `qm_gpus.sh` 和持久隔离清单。

```sh
# [显卡组合1]: (x8: 12345678)
buses=(88 89 b1 b2 3d 3e 1a 1b); args=()
# [显卡组合2]: (x5: 34567)
buses=(b1 b2 3d 3e 1a); args=()
# [显卡组合3]: (x6: 234567)
buses=(89 b1 b2 3d 3e 1a); args=()
```

### 设置 `hostpci` 参数

```sh
for i in "${!buses[@]}"; do args+=("-hostpci$i" "0000:${buses[$i]}:00,pcie=1"); done
```

```sh
qm set 101 "${args[@]}"
```

### 启动 VM

```sh
qm start 101
```

### 保存到一键脚本

`qm_gpus.sh`:

<<< @/notes/scripts/pve-vm/qm_gpus.sh
