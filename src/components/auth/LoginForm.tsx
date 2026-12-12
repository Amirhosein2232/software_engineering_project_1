import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useSnackbar } from "notistack";
import { useNavigate } from "react-router-dom";

import {
  Box,
  Button,
  Paper,
  TextField,
  Typography,
  CircularProgress,
} from "@mui/material";

import { useAuth } from "../../auth/AuthContext";

import { loginSchema, type LoginFormData } from "../../auth/auth.schemas";

const LoginForm = () => {
  const { signIn } = useAuth();
  const { enqueueSnackbar } = useSnackbar();
  const navigate = useNavigate();

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),

    defaultValues: {
      username: "",
      password: "",
    },
  });

  // Submit Login Form
  const onSubmit = async (values: LoginFormData) => {
    try {
      await signIn(values);

      enqueueSnackbar("با موفقیت وارد حساب کاربری شدید.", {
        variant: "success",
      });

      navigate("/dashboard", { replace: true });
    } catch {
      // API errors are handled by Axios Interceptors
    }
  };

  return (
    <Box
      dir="rtl"
      sx={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        bgcolor: "#f5f6fa",
        p: 2,
      }}
    >
      <Paper
        elevation={3}
        sx={{
          width: "100%",
          maxWidth: 420,
          p: 4,
          borderRadius: 3,
        }}
      >
        <Box sx={{ textAlign: "center", mb: 4 }}>
          <Typography variant="h5" gutterBottom sx={{ fontWeight: 700 }}>
            ورود به حساب کاربری
          </Typography>

          <Typography variant="body2" color="text.secondary">
            برای ادامه، اطلاعات حساب خود را وارد کنید.
          </Typography>
        </Box>

        <Box component="form" onSubmit={handleSubmit(onSubmit)} noValidate>
          {/* Username */}

          <TextField
            {...register("username")}
            label="نام کاربری"
            placeholder="نام کاربری خود را وارد کنید"
            fullWidth
            required
            autoFocus
            autoComplete="username"
            error={!!errors.username}
            helperText={errors.username?.message}
            sx={{ mb: 2 }}
            slotProps={{
              htmlInput: {
                dir: "ltr",
              },
            }}
          />

          {/* Password */}

          <TextField
            {...register("password")}
            label="رمز عبور"
            placeholder="رمز عبور خود را وارد کنید"
            type="password"
            fullWidth
            required
            autoComplete="current-password"
            error={!!errors.password}
            helperText={errors.password?.message}
            sx={{ mb: 3 }}
            slotProps={{
              htmlInput: {
                dir: "ltr",
              },
            }}
          />

          {/* Submit Button */}

          <Button
            type="submit"
            variant="contained"
            fullWidth
            size="large"
            disabled={isSubmitting}
            sx={{
              py: 1.4,
              borderRadius: 2,
              fontWeight: 700,
            }}
          >
            {isSubmitting ? (
              <CircularProgress size={24} color="inherit" />
            ) : (
              "ورود"
            )}
          </Button>
        </Box>

        {/* Signup Link */}

        <Box
          sx={{
            textAlign: "center",
            mt: 3,
          }}
        >
          <Typography variant="body2" color="text.secondary">
            حساب کاربری ندارید؟
          </Typography>

          <Button
            variant="text"
            onClick={() => navigate("/signup")}
            sx={{ mt: 0.5, fontWeight: 600 }}
          >
            ثبت‌نام کنید
          </Button>
        </Box>
      </Paper>
    </Box>
  );
};

export default LoginForm;
