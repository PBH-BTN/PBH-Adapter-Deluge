# PBH-Adapter-Deluge
一个 Deluge 插件，为 PeerBanHelper 提供所需的 Json RPC 接口

## 1.4.0 功能和兼容性

建议同时更新 PeerBanHelper 和本插件。确认 Deluge Web 已连接目标 deluged，并在该守护进程上启用插件。旧版 PBH 仍可调用原有的封禁和查询接口。

* 监控有连接的种子，包括暂时没有传输的 Peer。握手中的连接和未取得元数据的磁力任务暂不参与检查。PBH 中的「忽略私有种子」只影响监控，批量替换 Tracker 仍会检查全部任务，包括暂停和私有任务。
* 支持 IPv4、IPv6 单地址和 CIDR 网段。新版 PBH 使用 `update_blocklist` 同步增删项，插件重载或列表版本不符时，下一次同步会重新下发完整列表。插件保留启用前已有的 IP 过滤规则。请避免多个插件同时改写同一个 libtorrent IP 过滤器。
* 支持累计有效载荷流量、全局限速和监听端口管理。使用 AutoSTUN 更改端口时，Deluge 将关闭随机端口并使用指定端口。
* RPC 中种子和 Peer 的 `progress` 均为 0 到 100 的百分数，`progress_ppm` 为 Peer 的百万分比。旧版插件返回的 Peer `progress` 是 0 到 1 的小数。

在已安装 Deluge 和对应 libtorrent Python 绑定的环境中，可用 `python -m unittest discover -s tests -v` 运行测试。使用与 Deluge 相同的 Python 次版本及支持 Egg 的 setuptools，执行 `python setup.py bdist_egg`，产物位于 `dist/`。

## 下载 PBH-Adapter-Deluge 插件 Egg

在 [版本发布页](https://github.com/PBH-BTN/PBH-Adapter-Deluge/releases) 下载和您 Deluge 版本匹配的版本 Egg，如果没有特殊说明，请下载最新的。

## 在 Deluge 中安装

如果是 Linux 用户，请自行将 egg 放在配置文件夹中。

如果是 Windows 用户，请按照下列步骤操作：

打开 Deluge 配置菜单：
![image](https://github.com/PBH-BTN/PBH-Adapter-Deluge/assets/30802565/4a29ed95-1c17-4e53-b4c1-d0f52d7d3ed9)

转到 Plugins 菜单，点击 Install 按钮

![image](https://github.com/PBH-BTN/PBH-Adapter-Deluge/assets/30802565/22efe0e2-ca92-4a59-8b67-37875095aeea)

在弹出的选择文件对话框中，选择刚刚下载的 egg 文件：

![image](https://github.com/PBH-BTN/PBH-Adapter-Deluge/assets/30802565/a5214562-38ee-499c-9c80-59ec7505899b)

选择后，插件应该就会安装，返回 plugins 菜单，你应该已经看到了 PeerBanHelper 插件，请在前面的复选框中打勾启动，并保存退出。

![image](https://github.com/PBH-BTN/PBH-Adapter-Deluge/assets/30802565/adb53a25-f5bd-4e0a-bb94-2c33a35a6899)

## 在 PBH 中配置

点击 PBH 的新建下载器按钮，弹出的对话框中选择 Deluge 下载器。

![image](https://github.com/PBH-BTN/PBH-Adapter-Deluge/assets/30802565/00d0f5bb-793f-4364-a18f-9e7dc79817ec)

* 名称：起一个自己喜欢的名字
* 地址：填写你的 Deluge WebUI 地址
* 密码：填写你的 Deluge WebUI 密码
* RPC URL：如果不知道这是什么，请填写 `/json`
* 增量封禁：建议启用
* 验证 SSL 证书：根据实际情况填写，如果不知道这是什么，请保持默认


