请分析以上所有内容（音频/图片/文档），提取以下信息并以 JSON 格式返回：

1. text_summary: 所有内容的综合摘要（200字以内）
2. entities: 关键实体列表（人物、地点、组织、数字等）
3. relevant_to_question: 与用户问题直接相关的内容片段
4. audio_transcript: 如果有音频，提供转写文本
5. image_description: 如果有图片，提供内容描述

只返回 JSON，不要其他文字。