# Changelog

本项目使用语义化版本思路记录公开版本的重要变化。

## [Unreleased]

### Added

- 脱敏的 GitHub 开源仓库结构。
- 安全默认配置、贡献指南、安全策略和 Issue/PR 模板。
- Windows 和 Linux GitHub Actions 测试工作流。

## [1.0.0] - 2026-08-10

### Added

- `POST /ping` 兼容接口。
- IPv4/IPv6 目标 Ping。
- IPv4 目标不可达后的有边界同网段参考检查。
- CIDR 白名单、可选 API Key、来源限流和并发控制。
- 扫描结果缓存和轮转日志。
- PyInstaller Windows 单文件构建配置。
