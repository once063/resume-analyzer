# AI 简历分析系统

一个基于 Flask 的简历分析 Web 应用：用户上传简历（`.txt` / `.pdf` / `.docx`），系统提取文字，可结合岗位描述调用 OpenAI 兼容的大模型，返回结构化分析（评分、总评、优点、不足、建议）并保存历史记录。

## 功能

- 注册 / 登录（密码只存 scrypt 哈希，数据按用户隔离）
- 上传简历：支持 `.txt` / `.pdf` / `.docx`，最大 5MB
- 文字提取后可在页面上核对、修改正文
- 可选的岗位描述：有则按岗位匹配分析，无则通用分析
- 调用大模型返回固定 JSON，结果拆开展示
- 历史记录与详情，可下载原始简历

## 技术栈

- 后端：Python + Flask
- 前端：HTML + CSS + 少量原生 JavaScript
- 数据库：SQLite（无需单独安装）
- AI：任意 OpenAI 兼容的 chat/completions 接口

未配置大模型密钥时自动进入**演示模式**，方便先把整条链路跑通；配置后自动切换真实分析。

## 本地运行

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 启动
python app.py
```

浏览器打开 `http://localhost:5000`，注册账号即可使用。

Windows 用户可直接双击 `一键启动.bat`，会自动安装依赖、启动服务并打开浏览器。

## 接入真实大模型

复制 `.env.example` 为 `.env`，填写：

```
LLM_BASE_URL=你的接口地址
LLM_API_KEY=你的密钥
LLM_MODEL=模型名
SECRET_KEY=随便一串随机字符串
```

支持 DeepSeek、通义千问、Moonshot 等 OpenAI 兼容接口。

## 部署

项目自带 `Procfile`，可直接部署到 Render / Railway 等平台：

- Build: `pip install -r requirements.txt`
- Start: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1`

注意：SQLite 是本地文件，免费平台重启容器后数据会丢失，生产环境需挂载持久化磁盘或改用数据库服务。

## 项目结构

```
app.py          主程序与路由
config.py       配置（上传大小、数据库路径、大模型参数）
db.py           数据库读写
extractor.py    txt / pdf / docx 文字提取
llm.py          大模型调用与结果解析
templates/      页面模板
static/         样式与前端脚本
instance/       SQLite 数据库（运行时生成，不提交）
uploads/        上传的简历文件（运行时生成，不提交）
```
