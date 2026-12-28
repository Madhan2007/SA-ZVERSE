import { useContext } from 'react'
import { EntryFlowContext } from './entryFlowContext'

export function useEntryFlow() {
  const context = useContext(EntryFlowContext)
  if (!context) {
    throw new Error('useEntryFlow must be used within EntryFlowProvider.')
  }
  return context
}
