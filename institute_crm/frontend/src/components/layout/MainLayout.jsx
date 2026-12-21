import React, { useState } from 'react';
import { Box, Container, useMediaQuery } from '@mui/material';
import { Navbar } from './Navbar';
import { Sidebar, SIDEBAR_MOBILE_QUERY } from './Sidebar';

export const MainLayout = ({ children }) => {
  // Mobile (< md): overlay drawer, closed by default, opened from the navbar.
  const [mobileOpen, setMobileOpen] = useState(false);
  // Desktop: persistent rail, collapsible between 260px and the 72px icon rail.
  const [collapsed, setCollapsed] = useState(false);
  const isMobile = useMediaQuery(SIDEBAR_MOBILE_QUERY);

  const handleToggleSidebar = () => {
    if (isMobile) setMobileOpen(true);
    else setCollapsed((prev) => !prev);
  };

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh', backgroundColor: 'background.default' }}>
      <Sidebar
        open={mobileOpen}
        collapsed={collapsed}
        onClose={() => setMobileOpen(false)}
        onToggleCollapse={() => setCollapsed((prev) => !prev)}
      />
      <Box
        component="main"
        sx={{
          flexGrow: 1,
          minWidth: 0,
        }}
      >
        <Navbar onToggleSidebar={handleToggleSidebar} />
        <Container maxWidth="xl" sx={{ mt: 3, mb: 4 }}>
          {children}
        </Container>
      </Box>
    </Box>
  );
};
