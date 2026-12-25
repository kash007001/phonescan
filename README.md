<img src="packaging/icons/logo.png" width="96" alt="识机 PhoneScan">

# 识机 PhoneScan

iPhone 插上电脑，自动认出型号、容量、颜色、国家版本、IMEI 和序列号，录进表格。

[English](#english)

## 能做什么

- 自动识别，插一台录一台；同一台不会录两次
- 按任务分批，录错能删，删错能撤销
- 导出中英文对照的 Excel，带每个型号的数量统计
- Mac、Windows 软件；也能自己搭网页版，用电脑上的 Chrome 或 Edge 直接读手机
- 只读手机信息，不改手机里的任何东西
- 不登录时，数据只存在你自己的电脑上

第一次连接时，要在手机上点“信任”。

## 怎么用

需要 Python 3.12。

```bash
python3 -m venv venv
venv/bin/pip install -r packaging/requirements.txt
venv/bin/python iphone_scan.py
```

Windows 上把 `venv/bin/` 换成 `venv\Scripts\`，还要装苹果的 iPhone 驱动（装过 iTunes 就有）。

打包：Mac（M 芯片）运行 `bash packaging/build_mac.sh`；Windows 安装包由 [GitHub Actions](.github/workflows/windows.yml) 生成。

## 自己搭网页版

```bash
venv/bin/python web/server.py --admin 用户名 初始密码.txt
venv/bin/python web/server.py
```

第一条开管理员，初始密码写进那个文件。第二条启动，地址是 `http://localhost:8810`。放到公网必须用 https，配置样例在 [packaging/server](packaging/server)。

想让软件能登录你的网页版，在项目根目录建一个 `server.txt`，里面写一行网址。

## 还不确定的地方

- iPhone 16 Pro 的沙漠色和原色，苹果的资料互相矛盾，软件会标“待确认”，不猜
- Windows 电脑上用网页读手机，还没有实测
- Mac 软件只支持 M 芯片

## 协议

[PolyForm Noncommercial 1.0.0](LICENSE.md)：可以看、改、分享，**不能商用**。想商用，请[提一个 issue](../../issues) 联系授权。

界面字体 Hanken Grotesk 使用 [SIL OFL 1.1](web/site/hanken-OFL.txt)。

本项目和 Apple 没有关系。iPhone 是 Apple Inc. 的商标。

---

## English

Plug an iPhone into your computer and PhoneScan reads its model, storage, color, region, IMEI, and serial number into a spreadsheet.

- Adds each iPhone as you plug it in, and never adds the same one twice
- Groups iPhones by task, with delete and undo
- Exports a bilingual Excel file with a count for each model
- Runs on Mac and Windows, or as a self-hosted website that reads iPhones directly in desktop Chrome or Edge
- Only reads device information; it changes nothing on the iPhone
- Keeps data on your computer unless you sign in to a server

Tap Trust on the iPhone the first time you connect it.

**Run it** (Python 3.12):

```bash
python3 -m venv venv
venv/bin/pip install -r packaging/requirements.txt
venv/bin/python iphone_scan.py
```

On Windows, use `venv\Scripts\` instead of `venv/bin/`, and install Apple's iPhone driver (included with iTunes).

**Host the website:** run `web/server.py --admin NAME PASSWORD_FILE` to create an administrator, then run `web/server.py` and open `http://localhost:8810`. A public site needs HTTPS; see [packaging/server](packaging/server) for sample configuration. To let the desktop app sign in to your site, put its URL in `server.txt` in the project root.

**Known limits:** Desert and Natural Titanium on iPhone 16 Pro are marked unconfirmed because Apple's own data conflicts. Reading an iPhone in a browser on Windows is untested. The Mac app requires Apple silicon.

**License:** [PolyForm Noncommercial 1.0.0](LICENSE.md). You may use, modify, and share it for noncommercial purposes. For commercial use, [open an issue](../../issues) to ask about a license.

Not affiliated with Apple. iPhone is a trademark of Apple Inc.
