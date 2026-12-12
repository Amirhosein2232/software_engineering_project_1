import { Box, Button, Paper, Typography } from "@mui/material";

import { useNavigate } from "react-router-dom";

const ForbiddenPage = () => {
  const navigate = useNavigate();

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
        sx={{
          p: 5,
          textAlign: "center",
          borderRadius: 3,
          maxWidth: 420,
        }}
      >
        <Typography variant="h4" color="error" sx={{ fontWeight: 700 }}>
          403
        </Typography>

        <Typography variant="h6" sx={{ mt: 2, fontWeight: 600 }}>
          دسترسی غیرمجاز
        </Typography>

        <Typography color="text.secondary" sx={{ mt: 1 }}>
          شما مجوز دسترسی به این بخش را ندارید.
        </Typography>

        <Button
          variant="contained"
          sx={{ mt: 3 }}
          onClick={() => navigate("/dashboard")}
        >
          بازگشت به داشبورد
        </Button>
      </Paper>
    </Box>
  );
};

export default ForbiddenPage;
