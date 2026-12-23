import {
  type AccountInfo,
  CacheLookupPolicy,
  createStandardPublicClientApplication,
  InteractionRequiredAuthError,
  type IPublicClientApplication,
} from "@azure/msal-browser";

/** Values of the app registration. None of them is a secret. */
export interface EntraConfig {
  tenant_id: string;
  client_id: string;
  api_scope: string;
}

/** Sign-in with Microsoft Entra ID: authorization code flow with PKCE, in the same browser tab. */
export class EntraSignIn {
  private constructor(
    private readonly app: IPublicClientApplication,
    private readonly scopes: string[],
    private account: AccountInfo | null,
  ) {}

  /** Also completes a sign-in when Microsoft has just sent the user back to this page. */
  static async start(config: EntraConfig): Promise<EntraSignIn> {
    const app = await createStandardPublicClientApplication({
      auth: {
        clientId: config.client_id,
        authority: `https://login.microsoftonline.com/${config.tenant_id}`,
        redirectUri: window.location.origin,
      },
      // sessionStorage ends with the browser tab, which suits shared hospital computers.
      cache: { cacheLocation: "sessionStorage" },
    });
    const result = await app.handleRedirectPromise();
    return new EntraSignIn(app, [config.api_scope], result?.account ?? app.getAllAccounts()[0] ?? null);
  }

  get signedIn() {
    return this.account !== null;
  }

  signIn() {
    return this.app.loginRedirect({ scopes: this.scopes });
  }

  /** Also signs out of Microsoft in this browser, so that the next person can't continue the session. */
  signOut() {
    return this.app.logoutRedirect({ account: this.account });
  }

  /** The token is renewed when it is about to expire. Null means that the user has to sign in again. */
  async accessToken(): Promise<string | null> {
    if (!this.account) return null;
    try {
      const result = await this.app.acquireTokenSilent({
        scopes: this.scopes,
        account: this.account,
        // Without the hidden page that MSAL would try last, because the content security policy blocks frames.
        cacheLookupPolicy: CacheLookupPolicy.AccessTokenAndRefreshToken,
      });
      return result.accessToken;
    } catch (error) {
      if (!(error instanceof InteractionRequiredAuthError)) throw error;
      this.account = null;
      return null;
    }
  }
}
