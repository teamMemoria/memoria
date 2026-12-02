import '@vscode/codicons/dist/codicon.css'

const icons = {
  conversations: 'comment-discussion',
  knowledge: 'book',
  progress: 'graph-line',
  account: 'account',
  settings: 'settings-gear',
  search: 'search',
  arrowLeft: 'arrow-left',
  arrowRight: 'arrow-right',
  chevronDown: 'chevron-down',
  document: 'file-text',
  checklist: 'checklist',
  phone: 'device-mobile',
  info: 'info',
  check: 'check',
  close: 'close',
  lock: 'lock',
  plus: 'add',
  link: 'link',
}

export function Icon({
  name,
  size = 16,
}: {
  name: keyof typeof icons
  size?: number
}) {
  return (
    <span
      className={`codicon codicon-${icons[name]}`}
      style={{ fontSize: size, width: size, height: size }}
      aria-hidden="true"
    />
  )
}
