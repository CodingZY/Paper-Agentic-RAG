# case1 通过
输入：调用arxiv下载Transformer：Attention is All You Need.的pdf论文
流程：MinerU解析->LLM生成阅读报告->分块+向量化Qdrant存储
预期输出：paper_md出现md的解析结果，MySQL：arxiv_papers，paper_analysis_reports，graph_nodes，paper_chunks 插入一条数据

# case2 通过
输入：调用arxiv下载论文下面4篇论文，并构建知识图谱
DINO：Emerging Properties in Self-Supervised Vision Transformers
DINOv2: Learning Robust Visual Features without Supervision
DINOv3：self-distillation with no labels
Generative Region-Language Pretraining for Open-Ended Object Detection
流程：MinerU解析->LLM生成阅读报告->分块+向量化Qdrant存储->构建知识图谱
预期输出：paper_md出现md的解析结果，MySQL：arxiv_papers，paper_analysis_reports，graph_nodes，paper_chunks graph_edges 插入数据

# case3 通过
前端使用测试