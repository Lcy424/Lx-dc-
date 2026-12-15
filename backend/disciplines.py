"""Optional reading priorities. Only server-owned wording may enter the system role."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Discipline:
    name: str
    family: Literal["science", "humanities"]
    focus: str
    instruction: str
    terms: str  # Pipe separates phrases, including phrases with spaces.


# Signals describe research objects and methods, never individual papers or author names.
FIELDS = {
    "literature": Discipline(
        "文学与翻译",
        "humanities",
        "原作 · 译本 · 叙述者",
        "保留所用原文、不同译者或叙述者及其具体差异，区分人物发言、转引和作者解释。",
        "诗歌|詩歌|意象|译者|譯者|译本|譯本|翻译|翻譯|叙事|小说|文學|文学|poetry|poem|translation|translator|protagonist|fiction|narrative|literary",
    ),
    "history": Discipline(
        "历史与文献",
        "humanities",
        "史料 · 年代 · 考证",
        "区分原始史料、版本、后世记载和作者考证，保留纪年与地域边界。异文并列，纪年不换算。",
        "史料|歷史|历史|史學|史学|史書|史书|档案|檔案|出土|简牍|簡牘|古籍|考古|文獻史|制度史|法律史|朝代|archaeology|archaeological|archives|dynasty|palaeography|inscription",
    ),
    "philosophy": Discipline(
        "哲学与伦理",
        "humanities",
        "概念 · 论证 · 反例",
        "区分思想家的立场、作者的重释和反方意见。用各自的短引文说明前提与结论，不扩大适用范围。",
        "伦理|倫理|哲学|哲學|儒家|道德|形而上|认识论|詮釋學|ethics|ethical|moral|virtue|philosophy|philosophical|confucian|epistemology",
    ),
    "law": Discipline(
        "法学",
        "humanities",
        "法条 · 案件 · 评析",
        "按法域、时点和适用条件区分法条、裁判理由、当事人主张与作者评论。条号是引证，不作读数。",
        "法条|法條|判决|判決|法域|法学|法院|立法|裁判|司法|诉讼|法規|jurisdiction|statute|litigation|judgment|case law|legislation|court",
    ),
    "qualitative": Discipline(
        "访谈与社会研究",
        "humanities",
        "受访者 · 取样 · 主题",
        "交代研究对象、招募场景与编码方法，分别归属受访者原话、主题和作者推论，个案不外推，不补个人身份。",
        "访谈|訪談|受访|田野|民族志|扎根理论|質性|质性|口述|interview|interviewee|ethnography|qualitative|focus group|thematic analysis|grounded theory",
    ),
    "economics": Discipline(
        "经济与政策",
        "humanities",
        "样本 · 比较组 · 影响",
        "绑定时期、地区、样本、对照和估计量，保留方向、基准与识别假设。区分相关与因果、百分比与百分点。",
        "经济学|政策评估|回归|差分|工具变量|工资|家庭收入|支付意愿|economics|econometric|regression|household|income|difference-in-differences|instrumental variable|willingness to pay|willingness to accept|monetary|economic|ols|policy evaluation",
    ),
    "education": Discipline(
        "教育与心理",
        "humanities",
        "对象 · 量表 · 检验",
        "分清分组、样本层级、测量时点和量表。显著性必须保留检验对象和不等号，不把未显著解释为无效。",
        "教学|学生|量表|学习者|信度|问卷|心理学|认知|student|learning outcome|questionnaire|likert|psychology|psychological|cognitive|classroom|psychometric",
    ),
    "language": Discipline(
        "语言与数字人文",
        "humanities",
        "语料 · 标注 · 分析单位",
        "说明语料来源、筛选、标注和计数单位，区分人工标注与模型预测。例句、网络关系与解释须有各自依据。",
        "数字人文|语料库|語料庫|词频|词性|音系|韵律|语速|语音|corpus|corpora|linguistic|phonetic|prosody|intonation|syllable|speech rate|character network|digital humanities|narrative network|social network|computational humanities",
    ),
    "heritage": Discipline(
        "文物与艺术",
        "science",
        "作品 · 取样位置 · 鉴定",
        "辨别作品本体、参照样和后期修复层。仪器信号、材质鉴定与年代推断分开，不把推断写成定论。",
        "文物|颜料|顏料|壁画|彩绘|釉料|瓷器|博物馆|文保|pigment|watercolor|watercolour|mural|artefact|historical textile|painting|archaeometry|cultural heritage|artwork",
    ),
    "materials": Discipline(
        "材料与化学",
        "science",
        "样品 · 组成 · 性能",
        "将样品、配比基准、处理条件与对应性能绑定。区分试剂纯度、样品组成、测量值和他人报道，保留不同批次与器件。",
        "钙钛矿|薄膜|聚合物|前驱体|半导体|晶体|退火|催化剂|合金|纳米颗粒|perovskite|solar cell|photoelectric|thin film|polymer|alloy|annealing|nanoparticle|precursor|semiconductor|catalyst|electrolyte|band gap|heterojunction|morphology",
    ),
    "metrology": Discipline(
        "物理与计量",
        "science",
        "装置 · 校准 · 不确定度",
        "关联仪器、测量量、参照和误差，区分分辨率、精度和不确定度。仿真、标定与实测分别报告。",
        "干涉仪|激光器|重力仪|不确定度|冷原子|量子|标定|探测器|gravimeter|gravimetry|interferometer|interferometry|cold atom|atomic|calibration|uncertainty|detector|quantum",
    ),
    "astronomy": Discipline(
        "天文与空间",
        "science",
        "天体 · 波段 · 观测",
        "关联目标、历元、仪器与波段，分清直接观测、拟合和文献值。保留上限、视差及其误差，编号不作测量值。",
        "天体|恒星|望远镜|星系|视差|星团|红移|轨道周期|parallax|stellar|galaxy|telescope|astronomy|astrometry|astrometric|redshift|proper motion|declination|right ascension|meridian|mas|quasar|exoplanet",
    ),
    "earth": Discipline(
        "地学与环境",
        "science",
        "地点 · 时间 · 观测尺度",
        "绑定站点、时间窗口、介质与空间尺度。区别现场测量、遥感反演、模型情景和推断，地点不自行换成坐标。",
        "地质|土壤|气候|冰川|降雪|气溶胶|地层|沉积物|海洋|大气|生态|glacier|ice core|snowfall|snowflake|aerosol|sediment|soil|climate|seawater|ocean|ecology|geological|precipitation|remote sensing",
    ),
    "acoustics": Discipline(
        "音乐与声学",
        "science",
        "声源 · 录音 · 声学量",
        "交代声源、测点、场地和频段，区分乐谱、录音测量、声学仿真与听感评价。不同乐器或受试者分开。",
        "声学|乐器|混响|音高|歌唱|基频|弦乐|提琴|乐谱|acoustic|acoustics|reverberation|violin|soundboard|singer|singing|vocal|musical|fundamental frequency",
    ),
    "computing": Discipline(
        "计算机与算法",
        "science",
        "任务 · 数据集 · 指标",
        "一项结果绑定任务、模型、数据集、划分、指标与基线。区分训练和测试、消融和主结果，异口径不排名。",
        "数据集|神经网络|算法|消融|机器学习|准确率|召回率|dataset|neural network|benchmark|test set|training set|ablation|classifier|machine learning|precision and recall",
    ),
    "engineering": Discipline(
        "工程与能源",
        "science",
        "装置 · 工况 · 效率",
        "将设备、输入、输出、工况和效率口径对应。分清额定值、瞬时值与平均值，区分模拟工况与实测。",
        "电网|风机|光伏|发电|变流器|机器人|电机|负载|photovoltaic|turbine|wind power|power grid|inverter|robot|robotic|actuator|gripper|manipulator|grasping|generator|power conversion",
    ),
    "mechanics": Discipline(
        "力学与运动",
        "science",
        "对象 · 轨迹 · 受力",
        "区分初始条件、运动过程与结果，保留方向、接触面、试次及误差，模型预测与实测轨迹分开。",
        "摩擦|转速|冰壶|力学|加速度|运动学|应变|应力|friction|curling|kinematics|velocity|acceleration|trajectory|mechanics|strain|tensile strength",
    ),
    "formal": Discipline(
        "数学与统计",
        "science",
        "定义 · 假设 · 结论",
        "分清定义、定理假设、证明、反例和数值试验。保留符号范围和不等号，不把公式下标或算例当观测。",
        "定理|引理|推论|置信区间|假设检验|概率分布|统计推断|theorem|lemma|corollary|estimator|proof of|probability distribution|confidence interval|hypothesis testing",
    ),
}


def supplement(key: str, purpose: str) -> str:
    if not key:
        return ""
    field = FIELDS.get(key)
    if not field or (purpose in ("humanities", "science") and purpose != field.family):
        raise ValueError("请检查学科和研读视角。")
    return f"\n{field.name}。{field.instruction}只在本任务和选段内使用这些关注点，沿用原输出格式。"


def catalog():
    return {
        key: {
            "name": field.name,
            "family": field.family,
            "focus": field.focus,
            "terms": field.terms.split("|"),
            "prompt": supplement(key, field.family),
        }
        for key, field in FIELDS.items()
    }
