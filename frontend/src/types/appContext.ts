import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query'
import type { AccountSummary, DashboardResponse, GmailStatusResponse, JobStartResponse } from './dashboard'
import type { SyncRequestOptions } from '../services/api'

export interface AppOutletContext {
  dashboard: UseQueryResult<DashboardResponse, Error>
  data: DashboardResponse | undefined
  demoMode: boolean
  gmailStatus: GmailStatusResponse | undefined
  connectGmail: UseMutationResult<JobStartResponse, Error, void, unknown>
  syncGmail: UseMutationResult<JobStartResponse, Error, SyncRequestOptions, unknown>
  /** Account chosen in the sidebar; null only before any account is connected. */
  accountId: number | null
  accounts: AccountSummary[]
}
