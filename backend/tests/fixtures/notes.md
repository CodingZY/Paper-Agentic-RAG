# 测试笔记：开放词汇目标检测(OVOD)调研

## 背景
开放词汇目标检测（Open-Vocabulary Object Detection, OVOD）旨在识别训练集未见类别。
CLIP 等视觉-语言模型为该方向提供了对齐基础。

## 方法分类
### 基于 CLIP 对齐
WD-OLA 等方法借助 CLIP 文本侧嵌入对齐未见类别。
### 区域提议方法
以 RegionCLIP 为代表，先提议后分类。

## 小结
该领域仍有长尾类别鲁棒性不足的问题。
