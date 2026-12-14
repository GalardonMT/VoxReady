import React from 'react';
import { createRoot } from 'react-dom/client';
import { DownloadReportButton } from '../../src/components/common/DownloadReportButton';
import '../../src/app/globals.css';

sessionStorage.setItem('voxready_access_token', 'test-token');
createRoot(document.getElementById('root')!).render(<DownloadReportButton sessionId="test-session" />);
