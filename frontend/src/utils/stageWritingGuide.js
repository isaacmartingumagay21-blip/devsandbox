const guides = {
  clarification: {
    title: "编写需求澄清记录",
    description: "先明确业务规则与验收口径，记录已确认的事实和待确认问题。提交后将获得本阶段反馈。",
    placeholder: "说明业务目标、已确认规则、待确认事项及可验收示例。",
    outline: "一、业务目标与范围\n（这次要解决什么问题？任务范围如何界定？）\n\n二、已确认的业务规则\n（输入、输出、单位和计算规则是什么？依据哪条任务说明或澄清结果？）\n\n三、边界与待确认事项\n（哪些输入合法或非法？异常结果如何约定？还有哪些问题需要教师确认？）\n\n四、验收口径与具体示例\n（列出正常和边界输入及预期输出或异常；标明已确认与待确认的条件。）\n",
  },
  design: {
    title: "编写架构与接口设计方案",
    description: "依据已确认的需求，说明接口、职责和执行流程，并解释设计选择与验证计划。",
    placeholder: "说明接口契约、职责划分、处理顺序、设计取舍及验证计划。",
    outline: "一、设计目标与需求依据\n（本方案需要满足哪些已确认规则？）\n\n二、接口契约\n（函数或接口的参数、类型、返回结果与异常如何约定？调用方怎样使用？）\n\n三、职责划分与执行流程\n（按任务实际复杂度说明模块或函数职责；各处理步骤按什么顺序执行？）\n\n四、设计取舍与异常处理\n（为什么选择这种方案？边界与失败分支怎样遵循已确认约定？）\n\n五、验证计划\n（哪些具体用例能验证接口、流程和边界设计？预期结果是什么？）\n",
  },
  reading: {
    title: "编写代码阅读与接口对齐记录",
    description: "结合已有源码梳理调用关系和接口约定，用代码依据说明改动范围。",
    placeholder: "记录源码职责、调用链、接口差异、代码依据和回归范围。",
    outline: "一、现有职责与调用关系\n（入口、核心逻辑和依赖分别在哪里？数据如何流转？）\n\n二、接口与需求对齐\n（当前参数、返回结果与任务要求有哪些一致或不同之处？）\n\n三、问题与改动依据\n（哪些代码或运行现象支持你的判断？计划修改哪些职责或接口？）\n\n四、兼容与回归范围\n（哪些调用关系需要保留？用哪些用例检查修改后的行为？）\n",
  },
  diagnosis: {
    title: "编写排障报告",
    description: "用日志、源码或运行结果支撑根因判断，说明修复范围及验证方法。",
    placeholder: "说明故障现象、证据、根因、修复方案与验证方法。",
    outline: "一、故障现象\n（发生了什么？哪些数据说明存在问题？）\n\n二、根因分析\n（问题出在哪段流程？为什么会发生？有哪些证据？）\n\n三、修复方案\n（准备改哪里？如何保持原有接口可用？）\n\n四、验证方法\n（用哪些正常、边界或并发场景证明修复有效？）\n",
  },
  general: {
    title: "编写本阶段方案",
    description: "结合本阶段目标和左侧任务材料，说明判断依据、方案与验证方法。",
    placeholder: "按当前阶段说明目标、判断依据、方案与验收方法。",
    outline: "一、本阶段目标\n（需要完成什么交付？）\n\n二、事实与判断依据\n（哪些任务材料、源码或运行结果支持你的判断？）\n\n三、处理方案\n（准备怎样完成本阶段工作？有哪些边界与异常需要处理？）\n\n四、验收方法\n（用哪些具体场景检查结果？）\n",
  },
};

export function getStageWritingGuide(stageName = "") {
  const name = String(stageName);
  if (/澄清|需求分析/.test(name)) return guides.clarification;
  if (/架构|设计/.test(name)) return guides.design;
  if (/解读|阅读|接口对齐/.test(name)) return guides.reading;
  if (/排障|根因定位/.test(name)) return guides.diagnosis;
  return guides.general;
}

export function stageDraftKey(sessionId, stageName) {
  return JSON.stringify([sessionId, stageName]);
}

export function resolveStageDraft(drafts, sessionId, stageName, savedContent) {
  const key = stageDraftKey(sessionId, stageName);
  if (drafts.has(key)) return drafts.get(key);
  return savedContent || getStageWritingGuide(stageName).outline;
}

