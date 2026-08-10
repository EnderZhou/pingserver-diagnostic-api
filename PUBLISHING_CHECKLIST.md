# GitHub 发布前检查清单

## 权利和合规

- [ ] 确认本人或授权主体拥有代码、文档和项目名称的公开发布权。
- [ ] 确认劳动合同、单位知识产权制度和安全制度允许公开。
- [ ] 确认没有复制不兼容许可证的第三方代码。
- [ ] 确认 `NOTICE` 中的版权主体表述正确；如需实名署名，在获得授权后替换通用表述。

## 脱敏

- [ ] 不包含原项目的 `.git` 历史。
- [ ] 不包含 `config.json`、`.env`、日志、数据库或抓包文件。
- [ ] 不包含真实 API Key、Token、密码、Cookie 或证书私钥。
- [ ] 不包含真实内网地址、服务器名称、域名、用户名、工号或企业联系方式。
- [ ] 不包含 `build`、`dist`、`.venv` 和本地 IDE 配置。
- [ ] 使用 GitHub Secret Scanning 或其他密钥扫描工具复查首次提交。

## 仓库设置

- [ ] 仓库名称、描述和 Topics 使用通用表述。
- [ ] 默认分支为 `main`，启用分支保护并要求测试通过。
- [ ] 启用 Issues 和 Discussions。
- [ ] 启用 Private vulnerability reporting。
- [ ] 启用 Dependabot alerts 和依赖更新。
- [ ] 创建 `bug`、`enhancement`、`good first issue`、`help wanted`、`security` 等标签。
- [ ] 检查 GitHub Community Standards 页面。

## 发布验证

- [ ] 从一个全新目录 Clone 仓库。
- [ ] 按 README 创建虚拟环境并安装依赖。
- [ ] 复制 `config.example.json` 为 `config.json`。
- [ ] 运行全部自动化测试。
- [ ] 构建 Windows EXE，并确认配置文件保持外置。
- [ ] 验证示例配置只监听回环地址，且只允许文档保留网段。
- [ ] 创建首个版本标签和 Release Notes。

## 维护者信息

- [ ] 确认公开工作邮箱 `job@aroc.fun` 可以长期接收项目联系和安全报告。
- [ ] 如需公开署名，仅添加愿意长期公开的 GitHub Profile。
- [ ] 不公开工号、企业微信、内部邮箱、单位服务器信息或个人手机号。
