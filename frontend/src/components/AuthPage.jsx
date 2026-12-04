import React, { useState } from "react";
import {
  Briefcase,
  GraduationCap,
  Lock,
  LogIn,
  ShieldCheck,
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
    <div className="flex min-h-screen flex-col items-center justify-center bg-gradient-to-br from-slate-50 via-indigo-50/40 to-slate-100 p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-7 shadow-xl">
        {/* Brand Header */}
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Terminal className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-xl font-extrabold tracking-tight text-slate-900">
              职境工坊 DevSandbox
            </h1>
            <p className="text-xs text-slate-500">
              {status?.engine_mode_label || "多智能体企业岗位实训与交付验收 OPC 平台"}
            </p>
          </div>
        </div>

        {/* Mode Switcher */}
        <div className="mt-6 grid grid-cols-2 gap-1 rounded-xl bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError("");
            }}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-sm font-bold transition ${
              mode === "login"
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <LogIn className="h-4 w-4 text-indigo-600" />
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
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 text-sm font-bold transition ${
              mode === "register"
                ? "bg-white text-slate-900 shadow-sm"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <UserPlus className="h-4 w-4 text-emerald-600" />
            新用户注册
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {mode === "register" && (
            <div>
              <label className="mb-1.5 block text-xs font-bold text-slate-700">
                请选择你的身份角色
              </label>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => setRole("intern")}
                  className={`flex flex-col items-start rounded-xl border p-3 text-left transition ${
                    role === "intern"
                      ? "border-indigo-500 bg-indigo-50/70 ring-2 ring-indigo-100"
                      : "border-slate-200 hover:border-slate-300"
                  }`}
                >
                  <GraduationCap
                    className={`h-5 w-5 ${
                      role === "intern" ? "text-indigo-600" : "text-slate-400"
                    }`}
                  />
                  <span className="mt-1.5 text-sm font-bold text-slate-900">
                    学生 / 实习生
                  </span>
                  <span className="text-xs text-slate-500">进入实训工坊做题与排障</span>
                </button>
                <button
                  type="button"
                  onClick={() => setRole("enterprise")}
                  className={`flex flex-col items-start rounded-xl border p-3 text-left transition ${
                    role === "enterprise"
                      ? "border-emerald-500 bg-emerald-50/70 ring-2 ring-emerald-100"
                      : "border-slate-200 hover:border-slate-300"
                  }`}
                >
                  <Briefcase
                    className={`h-5 w-5 ${
                      role === "enterprise" ? "text-emerald-600" : "text-slate-400"
                    }`}
                  />
                  <span className="mt-1.5 text-sm font-bold text-slate-900">
                    企业主管 / HR
                  </span>
                  <span className="text-xs text-slate-500">发题配置、终审签批与 ROI</span>
                </button>
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-bold text-slate-700">
              登录账号
            </label>
            <div className="relative">
              <User className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入用户名"
                className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-bold text-slate-700">
              密码
            </label>
            <div className="relative">
              <Lock className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="请输入密码（至少 4 位）"
                className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          {mode === "register" && (
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-bold text-slate-700">
                  显示姓名
                </label>
                <input
                  type="text"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={role === "intern" ? "如：张同学" : "如：王主管"}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-bold text-slate-700">
                  {role === "intern" ? "院校/专业" : "企业/部门"}
                </label>
                <input
                  type="text"
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder={role === "intern" ? "如：计科23级" : "如：后端研发部"}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-800">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60"
          >
            {loading
              ? "验证中..."
              : mode === "login"
              ? "登录系统"
              : "完成注册并进入"}
          </button>
        </form>

        {/* Quick-fill Demo Accounts */}
        <div className="mt-5 rounded-xl border border-slate-200 bg-slate-50 p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-slate-700">
            <ShieldCheck className="h-4 w-4 text-indigo-600" />
            演示体验账号（点击一键填入）：
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => quickFill("student", "123456")}
              className="rounded-lg border border-indigo-200 bg-white px-2.5 py-2 text-left text-xs hover:bg-indigo-50"
            >
              <div className="font-bold text-indigo-800">🎓 学生账号</div>
              <div className="font-mono text-slate-600">student / 123456</div>
            </button>
            <button
              type="button"
              onClick={() => quickFill("enterprise", "123456")}
              className="rounded-lg border border-emerald-200 bg-white px-2.5 py-2 text-left text-xs hover:bg-emerald-50"
            >
              <div className="font-bold text-emerald-800">🏢 企业账号</div>
              <div className="font-mono text-slate-600">enterprise / 123456</div>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
