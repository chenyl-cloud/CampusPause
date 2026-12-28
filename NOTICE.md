# 来源与使用范围

## 项目内容

本仓库提供课间 CampusPause 的实现、模型参数、汇总结果、原创界面插图及使用示例。项目暂未指定开源许可证。公开可读不代表所有内容都可任意再分发。引用时请附上[仓库地址](https://github.com/chenyl-cloud/CampusPause)和所使用的提交版本。外部数据与服务分别适用其来源条款。

## 日记数据

训练使用 [Human Rhythms Dataset 的 Daily Surveys](https://github.com/HAI-lab-UVA/Human-Rhythms-Dataset/tree/3fe83300ca9726a1ff6755d235347bc63a976022/Cleaned_Raw_Data/Surveys/Daily_Surveys)。问卷与采集背景见 [Zhao 等人的研究，第 3.1.3 节、表 2](https://mariacardei.github.io/assets/pdf/rhythms_imwut.pdf)。使用数据前请阅读[发布方说明及引用要求](https://github.com/HAI-lab-UVA/Human-Rhythms-Dataset/tree/3fe83300ca9726a1ff6755d235347bc63a976022)。

V6 还在开发组用 [Fitbit Sleep Summary](https://github.com/HAI-lab-UVA/Human-Rhythms-Dataset/tree/3fe83300ca9726a1ff6755d235347bc63a976022/Cleaned_Raw_Data/Fitbit/Sleep_Summary) 做睡眠对照。只发布汇总指标。应用没有连接个人手环。

原始答卷、人员编号清单、个人轨迹和逐样本输出均未随仓库发布。示例日记和测试对话由项目构造，未从参与者答卷摘录。

## 天气与对话

[Weather by Open-Meteo](https://open-meteo.com/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[历史天气样例](examples/weather.json)和 [V6 次日预报](examples/weather_v6.json)按上海城市中心、东八区日期与指定时段提取小时值，组合气温、降水概率与天气代码，并生成室内备选标记。晴雨情景使用本地生成的数值。接入真实服务前请查看[接口定义](https://open-meteo.com/en/docs)和[使用条款](https://open-meteo.com/en/terms)。

联网对话样例由项目的虚构场景通过 [DeepSeek API](https://api-docs.deepseek.com/api/create-chat-completion/) 生成，历史样例按当时版本的校验和表达规则产生。V6.4 起由模型读取真实工具结果并组织回答。仓库不附服务凭据。
