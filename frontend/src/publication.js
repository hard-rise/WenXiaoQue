export function previewPublication(api, ids) {
  return api("/admin/issues/batch-publish/", { method: "POST", body: { ids } });
}
export function describeDelivery(review) {
  if (!review.smtp) return "本地模拟投递，不发送真实邮件";
  if (!review.emails) return "无有效收件人，仅在网站发布";
  return "向 " + review.readers + " 位读者安排 " + review.emails + " 封邮件";
}
