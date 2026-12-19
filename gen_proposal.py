"""生成《作品方案文档》(探图者计划 · 形式B 申报用)
运行: $MIMO_PYTHON gen_proposal.py
输出: 申报材料/作品方案文档.docx
"""
import platform
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree

OUT = Path(__file__).resolve().parent / "申报材料" / "作品方案文档.docx"
CJK = {"Windows": "Microsoft YaHei", "Darwin": "PingFang SC"}.get(platform.system(), "Noto Sans CJK SC")
NAVY = RGBColor(0x1F, 0x3A, 0x5F)


def patch_theme(doc):
    theme_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
    part = doc.part.part_related_by(theme_rel)
    xml = etree.fromstring(part.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    for latin in xml.xpath("//a:majorFont/a:latin | //a:minorFont/a:latin", namespaces=ns):
        latin.set("typeface", "Times New Roman")
    for font in xml.xpath("//a:majorFont/a:font | //a:minorFont/a:font", namespaces=ns):
        if font.get("script", "") in ("Hans", "Hant", "Jpan", "Hang"):
            font.set("typeface", CJK)
    part._blob = etree.tostring(xml, xml_declaration=True, encoding="UTF-8", standalone=True)


def set_style_font(style, size, bold=False, color=None):
    style.font.name = "Times New Roman"
    style.font.size = Pt(size)
    style.font.bold = bold
    if color:
        style.font.color.rgb = color
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), CJK)


def setup(doc):
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21.0), Cm(29.7)
    s.top_margin = s.bottom_margin = Cm(2.54)
    s.left_margin = s.right_margin = Cm(2.8)
    set_style_font(doc.styles["Normal"], 11)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.3
    doc.styles["Normal"].paragraph_format.space_after = Pt(6)
    for n, size in ((1, 16), (2, 13)):
        set_style_font(doc.styles[f"Heading {n}"], size, bold=True, color=NAVY)
        doc.styles[f"Heading {n}"].paragraph_format.space_before = Pt(12)
        doc.styles[f"Heading {n}"].paragraph_format.space_after = Pt(4)
    set_style_font(doc.styles["Title"], 22, bold=True, color=NAVY)
    set_style_font(doc.styles["List Bullet"], 11)


def h1(doc, t):
    doc.add_paragraph(t, style="Heading 1")


def h2(doc, t):
    doc.add_paragraph(t, style="Heading 2")


def p(doc, t):
    doc.add_paragraph(t, style="Normal")


def bullets(doc, items):
    for it in items:
        doc.add_paragraph(it, style="List Bullet")


def table(doc, header, rows):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = "Light Grid Accent 1"
    for i, name in enumerate(header):
        t.rows[0].cells[i].text = name
        for para in t.rows[0].cells[i].paragraphs:
            for r in para.runs:
                r.bold = True
    for ri, row in enumerate(rows, start=1):
        for ci, val in enumerate(row):
            t.rows[ri].cells[ci].text = str(val)
    # 行不跨页断裂：整行会被推到下一页，避免孤行挂在页顶
    from docx.oxml import OxmlElement
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
    doc.add_paragraph()


def build():
    doc = Document()
    patch_theme(doc)
    setup(doc)

    title = doc.add_paragraph("作品方案文档", style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph("松江大学城美食地图：基于高德开放平台的校园餐饮推荐工具")
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.runs[0].bold = True
    meta = doc.add_paragraph("探图者计划，形式 B（使用高德能力的应用），2026 年 12 月")
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER

    h1(doc, "一、背景与问题定义")
    p(doc, "“下课吃什么”是大学生每天面对三次的高频决策，却长期没有趁手的工具。通用平台存在三个结构性错位：其一，连锁品牌的标准化评分天然占优，本地小店和档口被淹没，而大学城真正的味道恰恰藏在后者里；其二，“便宜”与“划算”被混为一谈，八元的肉蛋堡价格诱人，却替代不了一顿正餐，现有平台的“人均越低越好”把解馋零食与充饥正餐放在同一把尺子上；其三，所有平台都以“当前位置”为圆心，没有“从我宿舍出发”的视角，学生的真实诉求是“十分钟步行范围内、现在想吃的那口”。")
    p(doc, "本作品面向松江大学城在校学生（覆盖多所高校、数万人群），以“同学自己的美食地图”为定位，解决从“刷二十分钟 App”到“三十秒定饭”的决策效率问题。")

    h1(doc, "二、方案概述")
    p(doc, "作品由两部分组成：一条可复用的餐饮数据流水线，和一个可交互的推荐网页。流水线基于高德开放平台接口，完成数据采集清洗和多源融合入库；网页端提供四维加权排名和多维筛选，并支持站内评价与三方跳转，全部功能已上线公网站点，打开即用。")
    bullets(doc, [
        "数据规模：松江大学城 607 家餐饮店，覆盖正餐、小吃、饮料、甜品、早饭五个品类",
        "推荐模型：口味、价格、距离、外卖四维加权，权重由用户实时调节，等级按全榜比例分档",
        "特色能力：宿舍出发点切换、连锁/食堂/纯外卖过滤、饱腹感折算、同学优缺点评价",
        "跳转闭环：高德店家详情页、美团、大众点评一键直达",
    ])

    h1(doc, "三、系统架构与技术实现")
    h2(doc, "3.1 数据层：多源采集与人工校准")
    p(doc, "数据来源分为四路并行融合：高德接口批量采集为主源，人工补录负责高德未收录的美食城档口，同学问卷提供口味评分与人数聚合，人工标注覆盖外卖能力、食堂判定、纯外卖判定等事实字段。所有数据通道均支持“先对账单预览、再人工核对、最后确认入库”的两段式流程，机器初筛、人工拍板，保证入库数据宁缺毋滥。")
    h2(doc, "3.2 模型层：从便宜到划算")
    p(doc, "综合分由口味、价格、距离、外卖加权构成，权重可调且实时重算。针对“好吃但吃不饱”的痛点，价格分引入两级修正。先按饱腹感折算等效价格（人均乘 3 再除以饱腹感，以“吃饱”为基准），再按品类基准线归一，正餐与零食各用各的价格尺，使八元小吃不再冒充正餐性价比。等级采用全榜百分比分档（S 为前 3%，依次到 D），数据量变化不影响等级含金量。")
    h2(doc, "3.3 应用层：可操作网页")
    p(doc, "网页端提供权重滑条与快捷预设（含当前所选高亮）、品类与因素筛选、星级评价弹窗、最新评价信息流和移动端紧凑布局。评价弹窗覆盖口味、环境、服务、性价比、饱腹感五维和优缺点文字，草稿暂存，保存才落库；移动端把等级、距离、外卖前置到店名行，无需横滑。桌面端与移动端分别适配，窄屏与横屏均保证关键信息完整可见。")

    h1(doc, "四、高德开放平台能力结合")
    p(doc, "作品对高德开放平台的使用贯穿数据、模型、跳转三个层次。")
    table(doc, ["接口能力", "用途", "调用规模与策略"], [
        ["POI 周边搜索 place/around", "餐饮主数据采集：店名、地址、坐标、品类、人均、评分", "8 个锚点，每点至多 10 页，多批次累积后按店名和坐标去重；单次批量控制在 80 次调用以内，低频自用"],
        ["地理编码 geocode", "宿舍与校园点位打点、人工加店的地址转坐标", "按需调用；地址模糊到“XX 美食城”一级即可定位"],
        ["POI ID 到店家详情页", "跳转到高德店家页（含评价、照片、营业信息）", "数据层导出 POI ID，前端拼接 amap.com/place 链接"],
        ["biz_ext 评分和人均字段", "口味基准分与价格分的输入", "随采集一次获得，与同学问卷分融合使用"],
    ])
    p(doc, "全部接口通过高德开放平台官方渠道调用并遵循使用规范；站点不抓取第三方平台的评价内容，评价体系为同学原创产出，数据使用边界清晰。")

    h1(doc, "五、AI 流程衔接")
    p(doc, "作品的开发全程采用“人定方向、AI 协作实现”的工作流，AI 深度参与需求拆解、模型设计、编码实现与测试修复四个阶段，并在版本历史中完整留痕（累计 39 个功能版本）。")
    bullets(doc, [
        "需求拆解：将“好吃但吃不饱”“外校同学进不去食堂”等口语化诉求，翻译为可计算的字段与规则（饱腹感折算、食堂准入标记）",
        "模型设计：共同推演价格分公式、比例分档边界，用真实数据分布校准阈值（如 S 档定为前 3% 以保持稀缺性）",
        "编码协作：数据流水线（Python）与交互前端的实现、重构与性能优化",
        "测试修复：以实测数据驱动缺陷修复。例如关键词“雪冰”误伤“蜜雪冰城”的判定规则收紧，浏览器缓存混搭导致的排名漂移靠版本戳击穿，分店名归一化撞车后改为精确匹配优先，这些修复均以测试用例固化",
    ])
    p(doc, "AI 流程的可复现性体现在每一步改动都有对应提交记录与验证脚本，任何人可按 README 复现整条流水线。")

    h1(doc, "六、业务价值与应用实效")
    p(doc, "价值主张可衡量。决策时间从“在多平台间反复比对二十分钟”压缩到“筛选加扫榜三十秒”。数据资产持续积累，包括 607 家门店、五品类分布、五个宿舍出发点的可达性矩阵和同学原创评价。数据同时具备布局分析能力，按宿舍区统计品类缺口与餐饮密度，可为“哪个片区缺正餐、哪里小吃过剩”提供选址参考，直接支撑商业决策场景。")
    p(doc, "反馈机制已内置。站内评价（五维和优缺点）与问卷导入双通道既是产品功能，也是持续的用户反馈来源。")

    h1(doc, "七、场景创新与差异化")
    table(doc, ["能力", "美团/大众点评", "高德地图", "本作品"], [
        ["宿舍出发点视角", "无", "仅当前位置", "5 个出发点任选，距离实时重算"],
        ["本地小店/档口", "被连锁淹没", "收录不全", "人工补录通道，美食城档口独家收录"],
        ["好吃与吃饱", "人均单一指标", "无", "饱腹感折算和品类价格基准线"],
        ["连锁噪音过滤", "无", "无", "一键剔除连锁、食堂、纯外卖"],
        ["同学真实评价", "陌生用户评价", "聚合评价", "同校同学原创优缺点评价"],
    ])

    h1(doc, "八、方法设计与可复用性")
    p(doc, "作品以配置驱动设计，搜索中心点、扫街锚点、品类关键词、价格基准线、出发点列表全部集中在配置文件中。更换城市或校区只需三步：修改中心点与锚点，运行数据更新脚本重建榜单，刷新网页，即可复用整套产品。数据导入工具（问卷、人工加店、外部数据）均采用对账单审核流，保证新场景下数据质量可控。")

    h1(doc, "九、商业潜力与社会价值")
    p(doc, "商业层面具备两条清晰路径：横向复制到其他大学城，配置化架构使边际成本极低；纵向为本地中小餐饮商户提供曝光与导流，榜单与评价直达商户。社会价值方面，作品免费普惠，降低学生决策成本。更重要的是为高德平台未收录的本地小店、美食城档口提供展示窗口，助力校园周边小微商户，兼具资源均衡与社区温度。")

    h1(doc, "十、作品信息")
    bullets(doc, [
        "在线作品：https://hreedd.github.io/songjiang-food-map/",
        "代码仓库：https://github.com/hreedd/songjiang-food-map",
        "技术栈：Python（数据流水线）、原生 HTML/JS（前端）与高德开放平台 API",
        "数据规模：607 家门店，5 大品类，5 个出发点，39 个功能版本",
    ])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(f"已生成：{OUT}")


if __name__ == "__main__":
    build()
