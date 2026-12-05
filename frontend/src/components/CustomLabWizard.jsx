import React, { useId, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FileCode,
  Plus,
  Trash2,
} from "lucide-react";

const STEPS = [
  { title: "业务需求", description: "明确学生要完成什么" },
  { title: "项目文件", description: "准备项目骨架与源码" },
  { title: "验收设置", description: "确认约定与自动检查" },
];
const STATE_LABELS = {
  unstarted: "从零构建 · 5 阶段",
  half_completed: "增量开发 · 4 阶段",
  completed: "故障排查 · 4 阶段",
};
const fieldClass =
  "mt-2 w-full rounded-lg border border-neutral-300 bg-white px-3.5 py-3 text-sm leading-6 text-neutral-900 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100";
const secondaryClass =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-neutral-300 bg-white px-3.5 py-2.5 text-sm font-medium text-neutral-700 hover:bg-neutral-50 disabled:opacity-50";

export default function CustomLabWizard({
  draft,
  onChange,
  activeFile,
  onSelectFile,
  onFileChange,
  onRenameFile,
  onSetEntry,
  onRemoveFile,
  onAddFile,
  onImportFiles,
  onGenerateTests,
  onFillSample,
  onSave,
  onCancel,
  saving,
  saveError,
}) {
  const [step, setStep] = useState(0);
  const [error, setError] = useState("");
  const headingRef = useRef(null);
  const id = useId();
  const entryFile = draft.files.find((file) => file.editable);
  const updateDraft = (field, value) => {
    setError("");
    onChange(field, value);
  };

  const validate = (index) => {
    if (index === 0 && (!draft.title.trim() || draft.brief.trim().length < 10))
      return "请填写课题名称，以及不少于 10 字的业务需求。";
    if (index === 1 && (!entryFile || !entryFile.content.trim()))
      return "请为项目选择一个接口入口，并填写入口文件的代码骨架。";
    if (index === 2 && !draft.tests.trim())
      return "请填写验收测试，或生成草稿后补充业务用例。";
    return "";
  };
  const goTo = (target) => {
    for (let index = 0; index < target; index += 1) {
      const message = validate(index);
      if (message) {
        setError(message);
        setStep(index);
        return;
      }
    }
    setError("");
    setStep(target);
    requestAnimationFrame(() => headingRef.current?.focus());
  };
  const save = () => {
    for (let index = 0; index < STEPS.length; index += 1) {
      const message = validate(index);
      if (message) {
        setError(message);
        setStep(index);
        return;
      }
    }
    setError("");
    onSave();
  };

  return (
    <div className="mt-6 min-w-0">
      <nav
        aria-label="创建课题步骤"
        className="grid grid-cols-3 gap-2 sm:gap-4"
      >
        {STEPS.map((item, index) => (
          <button
            key={item.title}
            type="button"
            aria-current={step === index ? "step" : undefined}
            disabled={saving}
            onClick={() => goTo(index)}
            className={`min-w-0 border-b-2 px-1 pb-4 text-left transition-colors sm:px-3 ${step === index ? "border-blue-600 text-blue-700" : "border-neutral-200 text-neutral-500 hover:border-neutral-400"}`}
          >
            <span className="flex flex-col items-center gap-2 whitespace-nowrap text-sm font-semibold sm:flex-row">
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs ${step === index ? "bg-blue-600 text-white" : "bg-neutral-100 text-neutral-600"}`}
              >
                {index < step ? <Check className="h-3.5 w-3.5" /> : index + 1}
              </span>
              {item.title}
            </span>
            <span className="mt-2 hidden pl-8 text-xs font-normal text-neutral-500 sm:block">
              {item.description}
            </span>
          </button>
        ))}
      </nav>

      <div className="py-6 sm:py-8">
        <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-medium text-neutral-500">
              第 {step + 1} 步，共 3 步
            </p>
            <h3
              ref={headingRef}
              tabIndex={-1}
              className="mt-1 text-lg font-semibold text-neutral-900 outline-none"
            >
              {STEPS[step].title}
            </h3>
            <p className="mt-2 text-sm leading-6 text-neutral-500">
              {step === 0
                ? "先写清业务目标和交付要求，下一步再准备代码。"
                : step === 1
                  ? "所有项目源码都向学生开放修改，验收脚本在下一步单独设置。"
                  : "学生可查看接口约定；验收脚本由教师保管，提交时自动运行。"}
            </p>
          </div>
          {step === 0 && (
            <button
              type="button"
              onClick={onFillSample}
              className={secondaryClass}
            >
              填入示例自定义课题
            </button>
          )}
        </div>

        {step === 0 && (
          <div className="mx-auto max-w-4xl space-y-6">
            <div className="grid gap-5 md:grid-cols-2">
              <label
                htmlFor={`${id}-title`}
                className="text-sm font-medium text-neutral-800"
              >
                自定义课题名称
                <input
                  id={`${id}-title`}
                  value={draft.title}
                  onChange={(event) => updateDraft("title", event.target.value)}
                  placeholder="如：社区团购订单结算服务"
                  className={fieldClass}
                />
              </label>
              <label
                htmlFor={`${id}-state`}
                className="text-sm font-medium text-neutral-800"
              >
                项目研发阶段
                <select
                  id={`${id}-state`}
                  value={draft.state}
                  onChange={(event) => updateDraft("state", event.target.value)}
                  className={fieldClass}
                >
                  <option value="unstarted">
                    从零构建：需求 → 架构 → 实现 → 压测 → 追问
                  </option>
                  <option value="half_completed">
                    增量开发：解读 → 改造 → 压测 → 追问
                  </option>
                  <option value="completed">
                    故障排查：定位 → 修复 → 回归 → 追问
                  </option>
                </select>
              </label>
            </div>
            <label
              htmlFor={`${id}-brief`}
              className="block text-sm font-medium text-neutral-800"
            >
              工单业务需求说明
              <textarea
                id={`${id}-brief`}
                rows={7}
                value={draft.brief}
                onChange={(event) => updateDraft("brief", event.target.value)}
                placeholder="说明业务背景、学生要完成的功能、交付要求及边界条件。"
                className={`${fieldClass} resize-y`}
              />
              <span className="mt-1.5 block text-xs font-normal text-neutral-500">
                保存时自动脱敏敏感信息。
              </span>
            </label>
            <details className="rounded-xl border border-neutral-200 bg-neutral-50 p-4">
              <summary className="cursor-pointer text-sm font-medium text-neutral-700">
                补充日志或项目上下文（可选）
                {draft.logs.trim() && (
                  <span className="ml-2 text-xs font-normal text-blue-700">
                    已填写
                  </span>
                )}
              </summary>
              <label
                htmlFor={`${id}-logs`}
                className="mt-4 block text-sm text-neutral-600"
              >
                供学生分析的背景材料
                <textarea
                  id={`${id}-logs`}
                  rows={5}
                  value={draft.logs}
                  onChange={(event) => updateDraft("logs", event.target.value)}
                  placeholder="可粘贴脱敏后的告警日志、旧需求或项目背景。"
                  className={`${fieldClass} resize-y font-mono`}
                />
              </label>
            </details>
          </div>
        )}

        {step === 1 && (
          <div className="min-w-0 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-neutral-500">
                {draft.files.length} 个项目文件
                <span className="mx-2 text-neutral-300">·</span>接口入口：
                <span className="break-all font-mono text-neutral-700">
                  {entryFile?.path || "尚未选择"}
                </span>
              </p>
              <div className="flex flex-wrap gap-2">
                <label className={`${secondaryClass} cursor-pointer`}>
                  导入 .py 文件
                  <input
                    aria-label="导入 Python 文件"
                    type="file"
                    accept=".py,text/x-python"
                    multiple
                    className="hidden"
                    onChange={(event) => {
                      onImportFiles(event.target.files);
                      event.target.value = "";
                    }}
                  />
                </label>
                <label className={`${secondaryClass} cursor-pointer`}>
                  导入项目文件夹
                  <input
                    aria-label="导入项目文件夹"
                    type="file"
                    accept=".py,text/x-python"
                    multiple
                    webkitdirectory=""
                    directory=""
                    className="hidden"
                    onChange={(event) => {
                      onImportFiles(event.target.files);
                      event.target.value = "";
                    }}
                  />
                </label>
                <button
                  type="button"
                  onClick={onAddFile}
                  className={secondaryClass}
                >
                  <Plus className="h-4 w-4" />
                  新增模块
                </button>
              </div>
            </div>
            <div className="grid min-w-0 overflow-hidden rounded-xl border border-neutral-200 md:grid-cols-[220px_minmax(0,1fr)]">
              <aside
                aria-label="项目文件目录"
                className="max-h-44 overflow-auto border-b border-neutral-200 bg-neutral-50 p-3 md:max-h-none md:border-b-0 md:border-r"
              >
                <p className="mb-3 px-2 text-xs font-medium text-neutral-500">
                  项目目录
                </p>
                <div className="space-y-1">
                  {draft.files.map((file) => (
                    <button
                      key={file.path}
                      type="button"
                      aria-pressed={activeFile?.path === file.path}
                      onClick={() => onSelectFile(file.path)}
                      title={file.path}
                      className={`flex w-full items-start gap-2 rounded-lg px-2.5 py-2.5 text-left text-xs ${activeFile?.path === file.path ? "bg-blue-50 font-medium text-blue-700" : "text-neutral-600 hover:bg-neutral-100"}`}
                    >
                      <FileCode className="mt-0.5 h-4 w-4 shrink-0" />
                      <span className="min-w-0 break-all font-mono">
                        {file.path}
                        {file.editable && (
                          <span className="mt-1 block font-sans text-[10px] font-normal text-neutral-500">
                            接口入口
                          </span>
                        )}
                      </span>
                    </button>
                  ))}
                </div>
              </aside>
              {activeFile && (
                <div className="min-w-0 bg-neutral-950">
                  <div className="flex flex-wrap items-center gap-3 border-b border-neutral-800 bg-neutral-900 p-3">
                    <label className="min-w-0 flex-1 basis-full text-xs text-neutral-400 sm:basis-0">
                      文件路径
                      <input
                        key={activeFile.path}
                        aria-label="项目文件路径"
                        defaultValue={activeFile.path}
                        onBlur={(event) => {
                          if (!onRenameFile(event.target.value))
                            event.target.value = activeFile.path;
                        }}
                        className="mt-1 w-full rounded-md border border-neutral-700 bg-neutral-800 px-3 py-2 font-mono text-xs text-neutral-100 focus:border-blue-400 focus:outline-none"
                      />
                    </label>
                    <button
                      type="button"
                      disabled={activeFile.editable}
                      onClick={() => onSetEntry(activeFile.path)}
                      className="self-end rounded-md border border-neutral-700 px-2.5 py-2 text-xs text-neutral-200 hover:bg-neutral-800 disabled:text-neutral-500"
                    >
                      {activeFile.editable ? "当前接口入口" : "设为接口入口"}
                    </button>
                    {draft.files.length > 1 && (
                      <button
                        type="button"
                        aria-label={`删除 ${activeFile.path}`}
                        onClick={() => onRemoveFile(activeFile.path)}
                        className="self-end rounded-md p-2 text-neutral-400 hover:bg-neutral-800 hover:text-red-300"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                  <textarea
                    aria-label="项目文件代码"
                    spellCheck={false}
                    wrap="off"
                    value={activeFile.content}
                    onChange={(event) =>
                      onFileChange({ content: event.target.value })
                    }
                    className="block h-[clamp(22rem,48vh,36rem)] w-full resize-y overflow-auto border-0 bg-neutral-950 p-5 font-mono text-[13px] leading-7 text-neutral-100 outline-none focus:ring-2 focus:ring-inset focus:ring-blue-500"
                  />
                </div>
              )}
            </div>
            <p className="text-xs leading-5 text-neutral-500">
              接口入口用于兼容单文件提交。多文件项目会按目录结构一起提交和检查。
            </p>
          </div>
        )}

        {step === 2 && (
          <div className="min-w-0 space-y-6">
            <div className="grid gap-3 rounded-xl bg-neutral-50 p-4 text-sm sm:grid-cols-3">
              <div className="min-w-0">
                <p className="text-xs text-neutral-500">课题名称</p>
                <p className="mt-1 break-words font-medium text-neutral-800">
                  {draft.title}
                </p>
              </div>
              <div>
                <p className="text-xs text-neutral-500">项目阶段</p>
                <p className="mt-1 font-medium text-neutral-800">
                  {STATE_LABELS[draft.state]}
                </p>
              </div>
              <div>
                <p className="text-xs text-neutral-500">项目文件</p>
                <p className="mt-1 font-medium text-neutral-800">
                  {draft.files.length} 个文件
                </p>
              </div>
            </div>
            <label
              htmlFor={`${id}-contract`}
              className="block text-sm font-medium text-neutral-800"
            >
              接口与验收约定（学生可见）
              <textarea
                id={`${id}-contract`}
                rows={5}
                value={draft.contractNotes}
                onChange={(event) =>
                  updateDraft("contractNotes", event.target.value)
                }
                placeholder="说明输入、返回值、成功与失败行为、边界条件，请勿填写参考实现。"
                className={`${fieldClass} resize-y`}
              />
            </label>
            <div className="min-w-0">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <label
                  htmlFor={`${id}-tests`}
                  className="text-sm font-medium text-neutral-800"
                >
                  自动验收测试{" "}
                  <span className="ml-1 font-mono text-xs font-normal text-neutral-500">
                    custom_tests.py
                  </span>
                </label>
                <button
                  type="button"
                  onClick={onGenerateTests}
                  className={secondaryClass}
                >
                  根据项目代码生成测试草稿
                </button>
              </div>
              <textarea
                id={`${id}-tests`}
                spellCheck={false}
                wrap="off"
                value={draft.tests}
                onChange={(event) => updateDraft("tests", event.target.value)}
                className="block h-80 w-full resize-y overflow-auto rounded-xl border border-neutral-800 bg-neutral-950 p-5 font-mono text-[13px] leading-7 text-emerald-300 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
              />
              <p className="mt-2 text-xs leading-5 text-neutral-500">
                生成的草稿只检查模块与接口是否存在，请补充业务输入、预期结果和边界用例。
              </p>
            </div>
          </div>
        )}
      </div>

      {(error || saveError) && (
        <p
          role="alert"
          className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm leading-6 text-red-700"
        >
          {error || saveError}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-4 border-t border-neutral-200 pt-5">
        <div>
          <button
            type="button"
            disabled={saving}
            onClick={onCancel}
            className="text-sm text-neutral-500 hover:text-neutral-800 disabled:opacity-50"
          >
            返回选用课题
          </button>
          <p className="mt-1 text-xs text-neutral-400">
            切换步骤保留内容；保存后再设置评分并发布口令。
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          {step > 0 && (
            <button
              type="button"
              disabled={saving}
              onClick={() => goTo(step - 1)}
              className={secondaryClass}
            >
              <ArrowLeft className="h-4 w-4" />
              上一步
            </button>
          )}
          <button
            type="button"
            disabled={saving}
            onClick={() => (step === 2 ? save() : goTo(step + 1))}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 py-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            {saving
              ? "检验入库中…"
              : step === 2
                ? "保存课题，前往发布"
                : `下一步：${STEPS[step + 1].title}`}
            {!saving && <ArrowRight className="h-4 w-4" />}
          </button>
        </div>
      </div>
    </div>
  );
}
