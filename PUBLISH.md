# 发布到 GitHub

这个目录已经是可直接上传的源码仓库结构，不包含本机数据库、exe、日志或缓存。

## 1. 创建仓库

在 GitHub 新建一个空仓库，例如 `mingjing-newslens`，不要勾选自动生成 README。

## 2. 上传

在本目录执行：

```bash
git init
git add .
git commit -m "feat: initial release of NewsLens"
git branch -M main
git remote add origin https://github.com/<你的账号>/<仓库名>.git
git push -u origin main
```

也可以直接在 GitHub 网页上传整个目录（不要上传 `data/*.db`、`dist/`、`build/`）。

## 3. 自动构建 Release

仓库包含：

```text
.github/workflows/release.yml
```

推送一个 `v*` 标签即可让 GitHub Actions 自动构建 Windows 便携包并挂到 Release：

```bash
git tag v1.3.0
git push origin v1.3.0
```

构建产物：

```text
明镜-便携版-Windows.zip
```

## 4. 仓库建议设置

- Description：`本地优先的科技/商业资讯雷达：跨信源核验、评论区摘要、中英对照、自动收藏`
- Topics：`news` `rss` `local-first` `python` `ai` `translation` `windows`
- 开启 Issues
- 开启 Discussions（可选）
- 在 About 里填写 Releases 链接

## 5. 不要提交的东西

`.gitignore` 已忽略：

- `data/*.db`、`data/logs/`
- `dist/`、`build/`、`*.spec`
- `明镜.exe`、`明镜-便携版/`、`明镜-便携版-Windows.zip`
- `__pycache__/`

源码仓库保持轻量，二进制通过 Release 分发。
