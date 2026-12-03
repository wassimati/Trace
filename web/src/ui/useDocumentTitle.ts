import { useEffect } from 'react'

/** Sets the tab title per screen ("Workspace · TRACE"), so each page has a unique title. */
export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · TRACE`
  }, [title])
}
