import React, { useState } from "react";
import {
  Briefcase,
  GraduationCap,
  Lock,
  LogIn,
  Terminal,
  User,
  UserPlus,
} from "lucide-react";
import { api, setStoredToken } from "../api";

export default function AuthPage({ status, onAuthenticated }) {
  const [mode, setMode] = useState("login"); // login | register
  const [username, setUsername] = useState("student");
  const [password, setPassword] = useState("123456");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState("intern"); // intern | enterprise
  const [orgName, setOrgName] = useState("");
  const [enterpriseInvite, setEnterpriseInvite] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      let res;
      if (mode === "login") {
        res = await api.login(username, password);
      } else {
        res = await api.register({
          username,
          password,
          display_name: displayName || username,
          role,
          org_name: orgName,
          enterprise_invite_code: enterpriseInvite,
        });
      }
      setStoredToken(res.token);
      onAuthenticated?.(res.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const quickFill = (u, p) => {
    setMode("login");
    setUsername(u);
    setPassword(p);
    setError("");
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#fafafa] p-6">
      <div className="w-full max-w-[420px] rounded-2xl border border-neutral-200 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.04)]">
        {/* Flat Product Mark */}
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-neutral-900 text-white">
            <Terminal className="h-5 w-5" strokeWidth={1.6} />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-neutral-900">
              职境工坊 DevSandbox
            </h1>
            <p className="text-xs text-neutral-500">
              个性化学习、岗位实训与就业匹配
            </p>
          </div>
        </div>

        {/* Quiet Mode Switcher */}
        <div className="mt-6 grid grid-cols-2 gap-1 rounded-lg bg-neutral-100 p-1">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError("");
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md py-2 text-xs font-medium transition-colors ${
              mode === "login"
                ? "bg-white text-neutral-900 shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                : "text-neutral-600 hover:text-neutral-900"
            }`}
          >
            <LogIn className="h-3.5 w-3.5" strokeWidth={1.6} />
            账号登录
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setUsername("");
              setPassword("");
              setError("");
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md py-2 text-xs font-medium transition-colors ${
              mode === "register"
                ? "bg-white text-neutral-900 shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                : "text-neutral-600 hover:text-neutral-900"
            }`}
          >
            <UserPlus className="h-3.5 w-3.5" strokeWidth={1.6} />
            新用户注册
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {mode === "register" && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-neutral-700">
                选择身份角色
              </label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setRole("intern")}
                  className={`flex flex-col items-start rounded-xl border p-3 text-left transition-colors ${
                    role === "intern"
                      ? "border-neutral-900 bg-neutral-50"
                      : "border-neutral-200 hover:border-neutral-300"
                  }`}
                >
                  <GraduationCap
                    className={`h-4 w-4 ${
                      role === "intern" ? "text-neutral-900" : "text-neutral-400"
                    }`}
                    strokeWidth={1.6}
                  />
                  <span className="mt-2 text-xs font-semibold text-neutral-900">
                    学生 / 实习生
                  </span>
                  <span className="mt-0.5 text-xs text-neutral-500">
                    进入工作台排障与开发
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setRole("enterprise")}
                  className={`flex flex-col items-start rounded-xl border p-3 text-left transition-colors ${
                    role === "enterprise"
                      ? "border-neutral-900 bg-neutral-50"
                      : "border-neutral-200 hover:border-neutral-300"
                  }`}
                >
                  <Briefcase
                    className={`h-4 w-4 ${
                      role === "enterprise" ? "text-neutral-900" : "text-neutral-400"
                    }`}
                    strokeWidth={1.6}
                  />
                  <span className="mt-2 text-xs font-semibold text-neutral-900">
                    企业主管 / HR
                  </span>
                  <span className="mt-0.5 text-xs text-neutral-500">
                    发布任务与验收审核
                  </span>
                </button>
              </div>
            </div>
          )}

          {mode === "register" && role === "enterprise" && (
            <label className="block text-xs font-medium text-neutral-700">
              企业邀请码
              <input type="password" required value={enterpriseInvite} onChange={(e) => setEnterpriseInvite(e.target.value)}
                autoComplete="off" placeholder="由企业负责人提供；体验可使用演示账号"
                className="mt-1.5 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm" />
            </label>
          )}
          <div>
            <label className="mb-1.5 block text-xs font-medium text-neutral-700">
              登录账号
            </label>
            <div className="relative">
              <User className="absolute left-3 top-2.5 h-4 w-4 text-neutral-400" strokeWidth={1.6} />
              <input
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="输入用户名"
                className="w-full rounded-lg border border-neutral-300 py-2 pl-9 pr-3 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-neutral-700">
              密码
            </label>
            <div className="relative">
              <Lock className="absolute left-3 top-2.5 h-4 w-4 text-neutral-400" strokeWidth={1.6} />
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="输入密码（至少 4 位）"
                className="w-full rounded-lg border border-neutral-300 py-2 pl-9 pr-3 text-sm text-neutral-900 focus:border-neutral-900 focus:outline-none"
              />
            </div>
          </div>

          {mode === "register" && (
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-medium text-neutral-700">
                  显示姓名
                </label>
                <input
                  type="text"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={role === "intern" ? "张同学" : "王主管"}
                  className="w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm focus:border-neutral-900 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-neutral-700">
                  {role === "intern" ? "院校与专业" : "企业与部门"}
                </label>
                <input
                  type="text"
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder={role === "intern" ? "计科 23 级" : "后端研发部"}
                  className="w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm focus:border-neutral-900 focus:outline-none"
                />
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-neutral-900 py-2.5 text-sm font-medium text-white transition-colors hover:bg-neutral-800 disabled:opacity-60"
          >
            {loading
              ? "验证中..."
              : mode === "login"
              ? "登录"
              : "注册并进入"}
          </button>
        </form>

        {/* Quiet Demo Account Presets */}
        <div className="mt-5 rounded-xl border border-neutral-200 bg-neutral-50 p-3">
          <div className="mb-2 text-xs font-medium text-neutral-500">
            预置演示账号（点击填入）
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => quickFill("student", "123456")}
              className="flex items-start gap-2 rounded-lg border border-neutral-200 bg-white px-2.5 py-2 text-left text-xs transition-colors hover:border-neutral-300 hover:bg-neutral-50"
            >
              <GraduationCap className="mt-0.5 h-3.5 w-3.5 shrink-0 text-neutral-500" strokeWidth={1.6} />
              <div>
                <div className="font-medium text-neutral-900">学生账号</div>
                <div className="font-mono text-xs text-neutral-500">student / 123456</div>
              </div>
            </button>
            <button
              type="button"
              onClick={() => quickFill("enterprise", "123456")}
              className="flex items-start gap-2 rounded-lg border border-neutral-200 bg-white px-2.5 py-2 text-left text-xs transition-colors hover:border-neutral-300 hover:bg-neutral-50"
            >
              <Briefcase className="mt-0.5 h-3.5 w-3.5 shrink-0 text-neutral-500" strokeWidth={1.6} />
              <div>
                <div className="font-medium text-neutral-900">企业账号</div>
                <div className="font-mono text-xs text-neutral-500">enterprise / 123456</div>
              </div>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
