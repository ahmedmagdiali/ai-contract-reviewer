import { Suspense } from "react";

import { LoginForm } from "@/features/authentication/login-form";

export default function LoginPage() {
  // useSearchParams() in the form requires a Suspense boundary.
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
