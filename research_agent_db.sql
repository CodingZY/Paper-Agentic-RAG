/*
 Navicat Premium Data Transfer

 Source Server         : localhost
 Source Server Type    : MySQL
 Source Server Version : 80039
 Source Host           : localhost:3306
 Source Schema         : research_agent_db

 Target Server Type    : MySQL
 Target Server Version : 80039
 File Encoding         : 65001

 Date: 10/07/2026 17:35:43
*/

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------
-- Table structure for arxiv_papers
-- ----------------------------
DROP TABLE IF EXISTS `arxiv_papers`;
CREATE TABLE `arxiv_papers`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `filename` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
  `title` varchar(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
  `abstract` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
  `authors` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
  `date` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL,
  `pdf_url` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_arxiv_papers_url`(`filename`) USING BTREE,
  INDEX `ix_arxiv_papers_date`(`date`) USING BTREE
) ENGINE = InnoDB AUTO_INCREMENT = 100 CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for paper_analysis_reports
-- ----------------------------
DROP TABLE IF EXISTS `paper_analysis_reports`;
CREATE TABLE `paper_analysis_reports`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL,
  `research_question` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '研究问题',
  `solved_problem` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '解决什么问题',
  `core_method` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '核心方法',
  `datasets_used` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '使用的数据集',
  `limitations` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '局限性',
  `experimental_results` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '实验结果',
  `key_conclusions` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '关键结论',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_paper_analysis_reports_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `paper_analysis_reports_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB AUTO_INCREMENT = 54 CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for paper_chunks
-- ----------------------------
DROP TABLE IF EXISTS `paper_chunks`;
CREATE TABLE `paper_chunks`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL COMMENT '所属论文，外键 arxiv_papers.id',
  `chunk_index` int(0) NOT NULL COMMENT '论文内分块序号',
  `path` varchar(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '树形层级路径（面包屑）',
  `type` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT 'text' COMMENT 'text/image/table',
  `content` mediumtext CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '分块核心内容富文本',
  `page_nums` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '块所在页码',
  `tokens` json NULL COMMENT '中文分词数组，供 BM25 检索',
  `connect_to` json NULL COMMENT '块间局部关联（如 [images/image-1.png] 占位符指向）',
  `qdrant_point_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT 'Qdrant paper_chunks collection 中对应 point 的 uuid',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_paper_chunks_paper_chunk`(`paper_id`, `chunk_index`) USING BTREE,
  INDEX `ix_paper_chunks_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `paper_chunks_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for graph_nodes
-- ----------------------------
DROP TABLE IF EXISTS `graph_nodes`;
CREATE TABLE `graph_nodes`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL COMMENT '所属论文，外键 arxiv_papers.id（一对一）',
  `top_keywords` json NULL COMMENT '从摘要抽取的 top 关键词数组',
  `top_entities` json NULL COMMENT '从摘要抽取的 top 类型化实体数组',
  `top_summary` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '完整摘要，作为节点 summary',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_graph_nodes_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `graph_nodes_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for graph_edges
-- ----------------------------
DROP TABLE IF EXISTS `graph_edges`;
CREATE TABLE `graph_edges`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `src_paper_id` int(0) NOT NULL,
  `dst_paper_id` int(0) NOT NULL,
  `shared_entities` json NULL COMMENT '共享实体集合',
  `weight` decimal(10,4) NULL COMMENT '连边得分（按实体/关键词文本长度加权重合度）',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_graph_edges_pair`(`src_paper_id`, `dst_paper_id`) USING BTREE,
  INDEX `ix_graph_edges_dst`(`dst_paper_id`) USING BTREE,
  CONSTRAINT `graph_edges_ibfk_1` FOREIGN KEY (`src_paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT `graph_edges_ibfk_2` FOREIGN KEY (`dst_paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for faqs
-- ----------------------------
DROP TABLE IF EXISTS `faqs`;
CREATE TABLE `faqs`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `question` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '用户提问原文',
  `answer` mediumtext CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '历史回答',
  `question_tokens` json NULL COMMENT '提问分词数组，供 BM25 检索',
  `qdrant_point_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT 'Qdrant faqs collection 中对应 point 的 uuid',
  `created_at` datetime NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  FULLTEXT INDEX `ft_faqs_question`(`question`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

SET FOREIGN_KEY_CHECKS = 1;
