export function Loading() {
  return <div className="state-notice"><span className="spinner" />正在加载数据…</div>
}

export function ErrorNotice({ message }: { message: string }) {
  return <div className="state-notice error">加载失败：{message}</div>
}

export function Empty({ message }: { message: string }) {
  return <div className="state-notice">{message}</div>
}
