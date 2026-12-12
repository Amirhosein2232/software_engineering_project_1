
import {
  Box,
  Button,
  Paper,
  Typography,
} from "@mui/material";

import { useAuth } from "../auth/AuthContext";

const DashboardPage = () => {
  const { user, signOut } = useAuth();

  return (
    <Box
      dir="rtl"
      sx={{
        minHeight: "100vh",
        bgcolor: "#f5f6fa",
        p: 4,
      }}
    >
      <Paper
        sx={{
          maxWidth: 700,
          mx: "auto",
          p: 4,
          borderRadius: 3,
        }}
      >
        <Typography variant="h5" sx={{ fontWeight: 700 }}>
          داشبورد
        </Typography>

        <Typography sx={{ mt: 2 }}>
          خوش آمدید {user?.full_name || user?.username}
        </Typography>

        <Typography sx={{ mt: 1 }}>
          نقش کاربری: {user?.role_name}
        </Typography>

        <Button
          variant="outlined"
          color="error"
          sx={{ mt: 3 }}
          onClick={signOut}
        >
          خروج از حساب
        </Button>

      </Paper>
    </Box>
  );
};

export default DashboardPage;
