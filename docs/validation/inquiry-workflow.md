# 从论文摘录到毕业生答复

## 采用的工作流

毕业的成员只需要能收发普通邮件。新生从组内记录或论文摘录提出一个具体问题。得到答复后，提问者核对原信、确认可公开的部分，再为下一届保存依据和判断。

| 参考 | 借鉴的做法 | 本机版的取舍 |
| --- | --- | --- |
| [Zotero 阅读器](https://www.zotero.org/support/pdf_reader) | 笔记保留引文和页码，便于回原页 | 在交接记录里重用原页链接，邮件显示题名、页码和所选内容 |
| [LabArchives](https://help.labarchives.com/hc/en-us/articles/11731459267732-Using-Comments-to-Communicate-with-Collaborators) 和 [Hypothesis](https://web.hypothes.is/mentions-notifications/) | 对具体条目发起讨论，定向通知相关成员 | 通讯录按课题维护。收件人无需工作台账号 |
| [GitLab 外部参与人](https://docs.gitlab.com/user/project/service_desk/external_participants/) 和 [回信关联](https://docs.gitlab.com/administration/reply_by_email/) | 用普通邮箱和原问题对话 | 仅核对提问人选择的邮件，匹配地址与回复编号。允许人工摘录 |
| [n8n 收集答复](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.sendemail/) | 发出问题并收集补充说明 | 本机版无需常驻工作流服务器或公开表单 |
| [FastAPI-Mail](https://github.com/sabuhish/fastapi-mail) 和 [Python 邮件组件](https://docs.python.org/3.12/library/smtplib.html) | SMTP 提交 | 采用 Python 标准库，使用项目原有 FastAPI 和同源校验 |
| [Mailpit](https://mailpit.axllent.org/docs/configuration/smtp/) | 隔离检查邮件正文、认证与加密方式 | 仅用于本地验证，不装入产品 |

## 两篇风机论文的实测

使用[毕业交接演练](graduation-handover.md)中已经交回的组会复算表。论文数据来自已发表的文章，组内姓名、邮箱、提问及回信是演练用的虚构内容。

- [Rathore 等，表 3](https://www.mdpi.com/1996-1073/16/7/3015)的第 2 行风速 3.06 m/s，表列 3.78 V、86 mA、0.3250 W。换算得 0.32508 W，尾差 0.00008 W。询问原始读数保留的精度，未将尾差认定为计算错误。
- [Rasheed 等，表 4](https://www.mdpi.com/2673-4591/111/1/21)对应的复算表末行包含空白。切换行后清除之前的原页与收件人，重新选择后只引用该行，四个缺项以「〔空白〕」显示。
- Chrome 桌面和 Edge 窄屏各用一个独立本机测试收件箱。临时测试程序只将已验证的连接目标替换为回环测试地址，使用临时证书。正式发信代码分别经过隐式 TLS 和 STARTTLS，核对授权、消息编号、收件人和正文。双击只发送一次。两个收件箱各收到一封，外部投递为零。
- 重新打开询问记录，选择错误的发件人或原信编号时均停止导入。正确的模拟回信含纯文本、HTML 和附件。只归档手动划选的答复，保留待跟进。完成回传、在独立库重复导入和再次换届，能回到第 12 页原文。交接包未含收发地址、签名、原始附件或授权码。

本轮没有使用真实师生邮箱、真实授权码或接收服务，具体邮箱的授权政策、投递和垃圾邮件过滤仍需按所在机构核实。询问模板在本机生成，不调用模型。

## 可重复检查

```powershell
uv run --locked pytest -q tests/unit/test_inquiry_mail.py tests/integration/test_inquiry.py
uv run --locked --group browser python -m scripts.check_inquiry_browser --channel chrome
uv run --locked --group browser python -m scripts.check_inquiry_browser --channel msedge
```

仓库中的自动测试使用临时数据库和发件替身，覆盖 1440、390 和 320 像素。测试不要求邮件账号，不联系任何外部收件人。详见[使用说明和数据边界](../contracts/group-inquiries.md)。
