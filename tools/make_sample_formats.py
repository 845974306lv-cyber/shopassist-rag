# -*- coding: utf-8 -*-
"""生成 3 个多格式样例文档（PDF 由 Chrome 打印，DOCX/PPTX 用库生成）。"""
from __future__ import annotations

import subprocess
from pathlib import Path

import docx
from pptx import Presentation
from pptx.util import Pt as PPt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "formats"
OUT.mkdir(parents=True, exist_ok=True)

DOCX = OUT / "大件家电安装服务说明.docx"
PPTX = OUT / "客服售后培训要点.pptx"
HTML = OUT / "生鲜冷链赔付补充说明.html"
PDF = OUT / "生鲜冷链赔付补充说明.pdf"


def make_docx() -> None:
    d = docx.Document()
    d.add_heading("大件家电安装服务说明", level=1)
    d.add_heading("一、适用范围", level=2)
    d.add_paragraph("本说明适用于冰箱、洗衣机、电视、空调等大件家电的配送与安装服务。")
    d.add_heading("二、安装预约", level=2)
    d.add_paragraph("签收后 48 小时内会有安装师傅电话预约，用户可改约一次，改约需提前 4 小时。")
    d.add_heading("三、安装费用", level=2)
    d.add_paragraph("基础安装免费；高空作业、打孔、加长管线按 50~200 元另收，师傅上门前会先报价。")
    d.add_heading("四、售后保障", level=2)
    d.add_paragraph("安装质量问题 30 天内免费返修；因安装导致的商品损坏由服务商承担赔付。")
    d.save(str(DOCX))


def make_pptx() -> None:
    prs = Presentation()
    slides = [
        ("客服售后培训要点", ["退款审核 24 小时内完成", "退款到账 1~3 个工作日", "大额订单转人工复核"]),
        ("工单处理流程", ["待审核 → 处理中 → 待寄回 → 退款中 → 已完成", "超时未寄回自动关闭", "驳回后 7 天内可申诉"]),
        ("常见话术", ["先共情再给方案", "涉及金额必须与政策一致", "不确定时转人工，不猜测"]),
    ]
    for title, lines in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        body = slide.placeholders[1]
        body.text = "\n".join(lines)
        for p in body.text_frame.paragraphs:
            p.font.size = PPt(18)
    prs.save(str(PPTX))


def make_pdf() -> None:
    html = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>body{font-family:"Microsoft YaHei";font-size:14px;line-height:1.8;padding:40px}
h1{color:#1f3f7a} h2{color:#2f5aa8;margin-top:18px}</style></head><body>
<h1>生鲜冷链赔付补充说明</h1>
<h2>一、赔付范围</h2>
<p>签收后 24 小时内出现化冻、变质、异味，可申请全额退款，无需寄回。</p>
<h2>二、赔付标准</h2>
<p>部分损坏按数量比例赔付；损坏超过 50% 全额退款；因无人签收导致的变质不在赔付范围。</p>
<h2>三、申请材料</h2>
<p>需提供实物照片或开箱视频、订单号；客服 24 小时内审核，1~3 个工作日到账。</p>
<h2>四、例外</h2>
<p>冷链商品不支持七天无理由退货，质量问题除外；赠品需一并退回。</p>
</body></html>"""
    HTML.write_text(html, encoding="utf-8")
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={PDF}", f"file:///{HTML.as_posix()}"],
                   check=False, capture_output=True)


if __name__ == "__main__":
    make_docx()
    make_pptx()
    make_pdf()
    for p in (DOCX, PPTX, PDF):
        print(p.name, p.stat().st_size // 1024, "KB")
