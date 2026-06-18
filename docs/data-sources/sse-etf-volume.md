# 数据源：上海证券交易所 ETF 规模

- **官方页面**：<https://www.sse.com.cn/market/funddata/volumn/etfvolumn/>
- **数据类型**：在沪市上市的 ETF 逐日**总份额**（单位：万份）
- **更新频率**：交易日收盘后更新当日数据

## 数据接口

页面本身是 JS 动态渲染的，表格数据通过下方 JSONP 接口加载。**可直接用 `requests` 调用，无需浏览器。**

### 请求

```
GET https://query.sse.com.cn/commonQuery.do
```

**查询参数：**

| 参数 | 说明 |
|------|------|
| `jsonCallBack` | JSONP 回调名，任意字符串即可（如 `jsonpCallback1`），返回体会以 `xxx(...)` 包裹 |
| `isPagination` | 是否分页，`true` |
| `pageHelp.pageSize` | 每页条数，站点原生默认 25；本项目用 **100**（温和与往返次数的折中），数据超过单页会自动翻页 |
| `pageHelp.pageNo` | 页码，从 `1` 开始 |
| `pageHelp.beginPage` / `pageHelp.endPage` | 分页起止页，通常都填当前页 |
| `pageHelp.cacheSize` | 缓存大小，填 `1` |
| `sqlId` | **核心**：`COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L` |
| `STAT_DATE` | 统计日期，留空 = 当天；填 `YYYY-MM-DD` 取历史 |
| `_` | 时间戳（毫秒），防缓存 |

### 返回

JSONP 包裹的 JSON，剥掉外层 `jsonpCallbackxxx(...)` 后形如：

```json
{
  "pageHelp": {
    "pageNo": 1,
    "pageSize": 25,
    "total": 600,
    "data": [
      {
        "STAT_DATE": "2026-06-18",
        "ETF_TYPE": "单市",
        "SEC_CODE": "510050",
        "SEC_NAME": "50ETF",
        "TOT_VOL": "769926.68",
        "NUM": "5"
      }
    ]
  }
}
```

**字段含义：**

| 字段 | 含义 | 示例 |
|------|------|------|
| `STAT_DATE` | 统计日期 | 2026-06-18 |
| `ETF_TYPE` | 类型（单市 / 跨市） | 单市 |
| `SEC_CODE` | 证券代码 | 510050 |
| `SEC_NAME` | 简写名称（页面不直接用） | 50ETF |
| `TOT_VOL` | **总份额（万份）** | 769926.68 |
| `NUM` | 序号 | 5 |

> ⚠️ `TOT_VOL` 是**总份额**，单位**万份**，不是规模/万元。

## 扩位简称（页面实际显示的名称）

页面表格里显示的是「上证50ETF华夏」这种**基金扩位简称**（带基金公司后缀），不是上面的 `SEC_NAME` 简写。它来自**第二个接口**：

```
GET https://query.sse.com.cn/security/stock/queryExpandName.do?secCodes=510050,510030,...
```

返回里 `result` 是 `[代码, 扩位简称]` 的列表：

```json
"result": [["510050","上证50ETF华夏"], ["510030","价值ETF华宝"]]
```

**拼接一行完整数据需要两个接口**：

| 想要的字段 | 来源 |
|------|------|
| 日期 `STAT_DATE` | `commonQuery.do` |
| 代码 `SEC_CODE` | `commonQuery.do` |
| 扩位简称 | `queryExpandName.do`（按代码批量查） |
| 总份额 `TOT_VOL`（万份） | `commonQuery.do` |

最终一行示例：

```
2026-06-18  510050  上证50ETF华夏  769926.68
```

## 备注

- 接口的发现过程见 [`docs/scripts/probe_etf_api.md`](../scripts/probe_etf_api.md)。
