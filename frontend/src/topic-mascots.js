const mapping = {
  "ai-industry": "company",
  company: "company",
  "AI 公司与产品": "company",
  "ai-math": "math",
  math: "math",
  "AI 与数学": "math",
  "ai-medicine": "medicine",
  medicine: "medicine",
  "AI 与医疗": "medicine",
  "ai-computing": "computing",
  computing: "computing",
  "AI 与计算机技术": "computing",
  "ai-education": "education",
  education: "education",
  "AI 与教育": "education",
  science: "science",
  "AI 与其他科学": "science",
  industry: "industry",
  "AI 与产业应用": "industry",
};
export const mascotKey = (value) =>
  mapping[value?.slug || value?.id || value] || "general";
