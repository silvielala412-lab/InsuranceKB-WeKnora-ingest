# 当前本地 V5 预览快照

`frontend-twelve.json` 是 2026-10-15 上传时本地 5174/8091 服务使用的最新十二款产品预览，逐字节复制自本地 `outputs/five-product-rerun-20261013/frontend-twelve.json`。仅供开发预览与人工复核，不表示正式发布。

运行服务时，将环境变量 `V5_PREVIEW_RUN_ARTIFACT` 指向本目录的 `frontend-twelve.json`；将 `PYTHONPATH` 指向仓库的 `harness/src`。从仓库根目录启动后端：

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'harness/src'
$env:V5_PREVIEW_RUN_ARTIFACT = Join-Path (Get-Location) 'dataset/local-preview-20261013/frontend-twelve.json'
$env:V5_PREVIEW_LLM_ENABLED = ''
$env:V5_SEARCH_LLM_ENABLED = ''
python -m uvicorn insurance_harness.v5_preview.api:app_factory --factory --host 0.0.0.0 --port 8091
```

在另一个终端进入 `frontend` 并运行 `npm run dev -- --host 0.0.0.0 --port 5174`，访问 `/v5-preview`。需预先安装 `harness/pyproject.toml` 与 `frontend/package.json` 中的依赖。预览无需新的模型调用。历史证据可能包含本地原始资料路径，跨电脑预览证据前需相应重映射。
