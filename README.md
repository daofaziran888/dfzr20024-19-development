# 古籍数字化修复管理平台

图书馆登记古籍、管理修复工序与扫描批次，追踪每册从入库到数字化的全流程。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 古籍登记 | `book` | 古籍 | 书名、著者、版本年代 |
| 修复工序 | `restore` | 修复单 | 古籍编号、损坏描述、修复方案 |
| 纸页检测 | `paper_test` | 检测记录 | 古籍编号、页号、纤维成分 |
| 扫描批次 | `scan_batch` | 扫描批 | 古籍编号、扫描页数、分辨率 |
| 版本比对 | `version_diff` | 比对记录 | 古籍编号、对照版本、异文条数 |
| 库房管理 | `storage` | 库房位置 | 库房编号、架号、层号 |
| 调阅记录 | `lend` | 调阅单 | 古籍编号、调阅人、调阅目的 |
| 专家鉴定 | `expert` | 鉴定单 | 古籍编号、鉴定领域、指派专家 |
| 损坏报告 | `damage` | 损坏记录 | 古籍编号、损坏类型、发现日期 |
| 数字发布 | `publish` | 数字版本 | 古籍编号、文件大小、开放范围 |
| 编目扩展 | `catalog` | 编目条目 | 古籍编号、分类号、主题词 |
| 读者反馈 | `feedback` | 反馈记录 | 古籍编号、反馈内容、反馈人 |
| 经费项目 | `grant` | 项目档案 | 项目名称、经费来源、金额 |
| 展览策划 | `exhibit` | 展览活动 | 展览主题、展品数量、开展日期 |
| 保险登记 | `insurance` | 保险单 | 古籍编号、保险公司、保额 |
| 释读记录 | `transcript` | 释读稿 | 古籍编号、原文段落、释读结果 |
| 温湿度监控 | `temp_monitor` | 环境数据 | 库房编号、记录时间、温度 |
| 缩微拍摄 | `microfilm` | 缩微胶卷 | 古籍编号、胶卷编号、拍摄帧数 |
| 装帧修复 | `bind_repair` | 装帧记录 | 古籍编号、装帧类型、修复材料 |
| 应急方案 | `emergency` | 应急记录 | 方案名称、适用场景、演练日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 纸页检测：同册批量抽检与抽检移送单

纸页检测在原有逐条登记之外，新增「同册多页一次提交」的批量抽检能力，前端入口为
`/paper_test` 页面内的「批量抽检 · 抽检移送单」面板（组件在 `frontend/src/paper/`），
后端领域逻辑在 `backend/app/sampling.py`，路由在 `backend/app/routers/sampling.py`，
批次/移送单文档存放在独立的 `runtime/sampling.sqlite3`（与模块仓库同库文件隔离，
避免撤回钩子与登记事务争用写锁）。

业务规则：

- **批量登记**：检测员选择同一古籍的多个页号，逐页填写 pH、纤维、墨迹、虫蛀、
  失败处与有效读数，一次提交生成抽检批次（`PC-...`）和抽检移送单（`YS-...`），
  每个合法页同时生成一条带稳定编号的纸页检测记录，批次可展开各页记录。
- **逐页 pH 校验**：每页独立执行 0–14 范围与数字校验。某页非法（如第 3 页填 15）
  只把该页置为「待纠正」并保留原因，同批合法页立即落库、办理结果完整保留。
- **断线幂等补录**：提交时携带同一 `batch_no` 重试/补录，已登记且仍有效的页沿用原
  检测记录编号（响应中 `skipped=true`），只补未成功页；移送单按批次唯一复用，
  不产生重复移送单或重复异常明细。
- **领取与逐页办理**：修复师在移送列表领取（记录领取人/时间），对具体异常页
  「逐页开工 → 完工确认」；正常页标记「无需修复」。
- **撤回冲突**：复核员撤回某页记录（专用撤回接口或纸页列表的「撤回记录」动作都会
  联动）后，若该页已在已领取移送单上且未完工，页面进入「待复核接续」冲突态并
  保留撤回人/原因/时间与原领取资格说明；其他异常页不受影响可继续办理。冲突页可
  「单独办理重新核对」（生成新检测记录、解除冲突、恢复待开工），或勾选知悉后
  「凭原单接续开工」；冲突未收口时不能完工，绝不会被误记为已完成。
- **确认快照与新申请隔离**：全部异常页完工后「移送确认」会冻结当时实际采用的检测页
  与读数（`confirmed_snapshot`，此后办理动作冻结）；已撤回记录不会出现在
  `/api/paper_test/claimable-pages` 与 `POST /api/paper_test/transfers/apply`
  的可办理集合中。
- 首次启动会幂等植入任务叙事场景：批次 `PC-20261206-BK0001-01`（BK-0001 第 1、3、5
  页；1、3 页严重酸化，5 页正常）与移送单 `YS-20261206-BK0001-01`（张师傅已领取、
  未逐页开工，第 3 页被孙复核撤回形成冲突）。

主要接口（均挂在 `/api` 下，业务失败返回 HTTP 200 + `{"ok": false, ...}`）：

| 方法与路径 | 说明 |
| --- | --- |
| `GET /paper_test/batches` / `/{batch_no}` | 抽检批次列表 / 详情（含逐页记录状态） |
| `POST /paper_test/batch-submit`（别名 `POST /paper_test/batches`） | 批量登记或同批次补录，body 含 `batch_no?`、`book_id`、`items[]` |
| `GET /paper_test/book-pages?book_id=` | 本册扫描页数与已检页号候选 |
| `GET /paper_test/transfers` / `/{transfer_no}` | 抽检移送单列表 / 详情（含逐页任务与快照） |
| `GET /paper_test/claimable-pages?book_id=` | 新移送申请可办理的有效异常页（排除已撤回） |
| `POST /paper_test/transfers/apply` | 由有效异常记录新建移送申请（撤回页被拒绝） |
| `POST /paper_test/transfers/{no}/claim` | 修复师领取移送单 |
| `POST /paper_test/transfers/{no}/pages/{page}/start` | 逐页开工（冲突页需 `acknowledge_conflict=true`） |
| `POST /paper_test/transfers/{no}/pages/{page}/complete` | 逐页完工 |
| `POST /paper_test/transfers/{no}/pages/{page}/recheck` | 冲突页单独重新核对（生成新记录） |
| `POST /paper_test/transfers/{no}/confirm` | 移送确认并冻结采用读数快照 |
| `POST /paper_test/records/{record_id}/withdraw` | 复核员撤回记录并传播冲突 |

回归测试：`backend/tests/test_batch_sampling.py` 覆盖上述全部主线
（含 pH=15 部分成功、断线补录编号不变、无重复移送、领取/撤回冲突、重新核对、
确认快照与撤回页隔离），与原有 `test_business.py` 一起可直接运行。

