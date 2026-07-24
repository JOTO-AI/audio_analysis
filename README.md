# SAIC Dify Bubble Plot Demo

一个轻量前后端 demo：后端以 SSE 流式输出 Dify 工作流结果，前端读取第一个 JSON dict 的 `model_evaluation.interested_features`，再结合 mock feature 数据绘制气泡图。

## 启动

先确认项目根目录有 `.env` 文件，然后运行：

```powershell
python .\backend\server.py
```

打开：

```text
http://127.0.0.1:8010
```

## .env 参数

项目根目录的 `.env` 用来放本地服务和 Dify 参数：

```dotenv
PORT=8010
DIFY_API_URL=https://dify.jototech.cn
DIFY_API_KEY=
DIFY_USER=saic-demo-user
DIFY_AUDIO_INPUT_NAME=audio
DIFY_INPUTS={}
```

说明：

- `PORT`：本地后端端口。
- `DIFY_API_URL`：Dify API 地址，可以填 `https://dify.jototech.cn`，也可以填完整 `/v1/workflows/run` 地址。
- `DIFY_API_KEY`：Dify workflow app 的 API Key。留空时使用内置 mock Dify 输出。
- `DIFY_USER`：传给 Dify 的 user 标识。
- `DIFY_AUDIO_INPUT_NAME`：Dify Start 节点里的音频文件变量名，必须和工作流配置一致。
- `DIFY_INPUTS`：传给 Dify workflow 的 `inputs`，必须是 JSON object 字符串。

示例：

```dotenv
DIFY_AUDIO_INPUT_NAME=audio
DIFY_INPUTS={"query":"荣威 D7 DMH 和 RX5 家庭出游对比"}
```

当 `DIFY_API_KEY` 不为空时，前端选择的音频会先被提交给后端；后端再调用 Dify 的 `/files/upload` 上传音频，并把返回的 `id` 作为单个 file object：

```json
{
  "transfer_method": "local_file",
  "upload_file_id": "uploaded-file-id",
  "type": "audio"
}
```

放进 `inputs.audio` 后启动 `/workflows/run` 流式执行。当前工作流的 `audio` 变量是单个 File，因此最终请求结构等价于：

```json
{
  "inputs": {
    "audio": {
      "transfer_method": "local_file",
      "upload_file_id": "uploaded-file-id",
      "type": "audio"
    }
  },
  "response_mode": "streaming",
  "user": "saic-demo-user"
}
```

## Mock Feature 字段

mock 数据只会从这些 feature 中随机采样，数量每次刷新随机：

```json
[
  "续航里程",
  "充电速度",
  "混动省油",
  "动力性能",
  "空间表现",
  "舒适性配置",
  "车载冰箱",
  "座椅放倒",
  "智能座舱",
  "辅助驾驶",
  "安全配置",
  "隔音效果",
  "底盘舒适性",
  "后备箱空间"
]
```
