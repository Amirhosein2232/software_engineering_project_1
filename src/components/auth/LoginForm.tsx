import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link, useNavigate } from "react-router-dom";
import { UserRound } from "lucide-react";
import { useAuth } from "../../auth/AuthContext";
import { loginSchema, type LoginFormData } from "../../auth/auth.schemas";
import { getApiErrorMessage } from "../../api/error-handler";
import { AuthLayout } from "./AuthLayout";
import { TextField } from "../ui/TextField";
import { Button } from "../ui/Button";
import { Alert } from "../ui/Feedback";
export default function LoginForm() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: "", password: "" },
  });
  async function submit(values: LoginFormData) {
    setError("");
    try {
      await signIn(values);
      navigate("/dashboard", { replace: true });
    } catch (cause) {
      setError(getApiErrorMessage(cause));
    }
  }
  return (
    <AuthLayout
      title="ورود به حساب کاربری"
      description="نام کاربری و رمز عبور خود را وارد کنید."
    >
      <form className="login-form" onSubmit={handleSubmit(submit)} noValidate>
        <TextField
          {...register("username")}
          label="نام کاربری"
          placeholder="نام کاربری شما"
          autoComplete="username"
          dir="ltr"
          icon={<UserRound size={18} />}
          error={errors.username?.message}
          disabled={isSubmitting}
        />
        <TextField
          {...register("password")}
          label="رمز عبور"
          placeholder="رمز عبور شما"
          type="password"
          autoComplete="current-password"
          dir="ltr"
          error={errors.password?.message}
          disabled={isSubmitting}
        />
        {error && <Alert>{error}</Alert>}
        <Button type="submit" loading={isSubmitting} className="login-submit">
          {isSubmitting ? "در حال ورود…" : "ورود"}
        </Button>
      </form>
      <p className="auth-signup-link">
        <span>حساب ندارید؟</span>
        <Link to="/signup">ساخت حساب دانشجویی</Link>
      </p>
    </AuthLayout>
  );
}
