import test from "node:test";
import assert from "node:assert/strict";
import { getStageWritingGuide, resolveStageDraft, stageDraftKey } from "../src/utils/stageWritingGuide.js";

test("需求澄清与设计分别引导确认规则和制定方案", () => {
  const requirements = getStageWritingGuide("模糊需求澄清");
  const design = getStageWritingGuide("架构与接口设计");
  assert.notEqual(requirements.outline, design.outline);
  assert.notEqual(requirements.title, design.title);
  assert.notEqual(requirements.description, design.description);
  assert.match(requirements.outline, /待确认/);
  assert.match(requirements.outline, /预期输出或异常/);
  assert.match(design.outline, /执行流程/);
  assert.match(design.outline, /设计取舍/);
});

test("代码阅读、排障及未知阶段都有适当的引导", () => {
  assert.match(getStageWritingGuide("遗留代码解读与接口对齐").outline, /调用关系/);
  assert.match(getStageWritingGuide("日志排障与根因定位").outline, /根因分析/);
  assert.match(getStageWritingGuide("新增阶段").outline, /本阶段目标/);
  assert.equal(getStageWritingGuide().title, "编写本阶段方案");
});

test("新模板不会覆盖已提交报告，阶段草稿不串到其他任务", () => {
  const drafts = new Map();
  const requirement = "模糊需求澄清";
  const design = "架构与接口设计";
  const submitted = "已经提交的需求记录，保留原文。";
  assert.equal(resolveStageDraft(drafts, "session-a", requirement, submitted), submitted);
  drafts.set(stageDraftKey("session-a", requirement), "尚未提交的新草稿");
  drafts.set(stageDraftKey("session-a", design), "");
  assert.equal(resolveStageDraft(drafts, "session-a", requirement, submitted), "尚未提交的新草稿");
  assert.equal(resolveStageDraft(drafts, "session-a", design, "旧设计"), "");
  assert.equal(resolveStageDraft(drafts, "session-b", requirement, "另一任务"), "另一任务");
  drafts.set(stageDraftKey("session-a", design), getStageWritingGuide(design).outline);
  assert.equal(resolveStageDraft(drafts, "session-a", requirement, submitted), "尚未提交的新草稿");
  assert.equal(resolveStageDraft(drafts, "session-a", design), getStageWritingGuide(design).outline);
  assert.equal(resolveStageDraft(drafts, "fresh-session", design), "");
});

