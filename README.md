# 松江大学城美食表

用高德地图 POI 数据 + 打分模型，生成「下课十分钟能吃到的性价比榜单」。

## 快速开始

1. **申请高德 Key**（免费）：打开 https://lbs.amap.com 注册 → 控制台 → 「我的应用」→ 创建应用 → 添加 Key，服务平台选 **Web服务**，把 Key 填进 `config.py` 的 `AMAP_KEY`。
2. 拉数据：

   ```
   python fetch_poi.py
   ```

3. 清洗出榜单：

   ```
   python clean.py
   ```

4. 结果在 `data/clean/`：`food_table.csv`（全量表）+ `food_rank.md`（Top20 榜单）。

## 项目结构

```
config.py      配置（Key、中心点、权重）
fetch_poi.py   调高德 API 拉原始数据 → data/raw/
clean.py       清洗 + 打分模型 → data/clean/
```

## 打分模型

综合分 = 0.45 × 口味(评分) + 0.25 × 价格(人均越低越好) + 0.30 × 距离(越近越好)，权重在 `config.py` 里可调。没有人均/评分数据的店给中性分，不会一票淘汰。

## 数据合规（重要）

- 只用高德官方 API 获取公开 POI 信息，**不爬美团/点评**（反爬严格且有合规风险）
- 低频自用（单次 ≤125 条），不对数据商用、转卖
- 不收集任何用户个人数据

## 后期怎么加数据

| 数据类型 | 操作 | 说明 |
|---|---|---|
| 新一批店铺 | 双击 `更新数据.bat`（可输入新地址换中心） | 每次生成带时间戳的批次文件，多批自动累积不覆盖 |
| 人工标注 | 编辑 `data/labels.csv` | 列：`name,delivery,delivery_only`（1/0，留空=不覆盖该项） |
| 问卷评分 | 两段式：`python import_survey.py 问卷文件.csv` 生成对账单 → 核对修改 → `python import_survey.py --commit` 入库 | 对账单 `data/survey_review.csv` 里改 matched_name 修正错配、留空拒收；列名认不出加 `--name-col 列名 --taste-col 列名` |
| 手工加店 | 编辑 `data/manual.csv` | 字段同 POI：name,address,category,lng,lat,rating,cost；坐标可用高德坐标拾取器查 |

改完任何数据后重跑 `python clean.py`（或 `更新数据.bat`），榜单和网页（data.js）同步更新。

## 出发点（宿舍）

网页端可切换出发点（工技大东门 / 一、二、三期宿舍 / 学生公寓），距离与打分按所选点实时重算。加新出发点：在 `config.py` 的 `DORMS` 里加一行 `"名字": "经度,纬度"`。

## 后续可以加的

- [ ] 自己和同学的人肉评分（问卷收集，独家数据）
- [ ] 出餐速度、午高峰排队时长维度
- [ ] 可视化地图（folium）或小红书风格榜单图
