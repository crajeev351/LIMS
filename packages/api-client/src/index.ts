/**
 * Base API client placeholder. Implementation completed in Level L0.9.
 */
export interface ApiClientConfig {
  baseUrl: string;
  timeoutMs?: number;
}

export class ApiClient {
  constructor(public readonly config: ApiClientConfig) {}
}
