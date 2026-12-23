from cnocr import CnOcr
# 加载图片
img_fp = './test.png'
# 初始化 OCR 对象
ocr = CnOcr()
# 进行 OCR 识别
out = ocr.ocr(img_fp)
# 打印识别结果
print(out)
