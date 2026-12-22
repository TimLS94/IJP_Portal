declare module "@/context/AuthContext" {
  interface User {
    id: number;
    email: string;
    role: "applicant" | "company" | "admin";
    portal?: "jobon" | "ijp" | null;
    has_password?: boolean | null;
    preferred_language?: "de" | "en" | "es" | "ru" | null;
  }

  interface MfaChallengeData {
    mfa_required: true;
    mfa_setup: boolean;
    mfa_token: string;
    email: string;
  }

  type LoginResult = (User & { mfa?: undefined }) | { mfa: MfaChallengeData };

  interface AuthContextType {
    user: User | null;
    loading: boolean;
    login: (email: string, password: string) => Promise<LoginResult>;
    finishLogin: (token: string, userData: User) => User;
    setAuth: (token: string, userData: User) => void;
    registerApplicant: (
      email: string,
      password: string,
      firstName: string,
      lastName: string,
      sourceToken?: string | null,
      portal?: "jobon" | "ijp" | null
    ) => Promise<User>;
    registerCompany: (
      email: string,
      password: string,
      companyName: string
    ) => Promise<User>;
    setLanguage: (language: "de" | "en" | "es" | "ru") => Promise<void>;
    updateUser: (patch: Partial<User>) => void;
    logout: () => void;
    isAuthenticated: boolean;
    isApplicant: boolean;
    isCompany: boolean;
    isAdmin: boolean;
  }

  export function AuthProvider(props: { children: React.ReactNode }): JSX.Element;
  export function useAuth(): AuthContextType;
}
