import React from 'react';
import { createRoot } from 'react-dom/client';
import { DownloadReportButton } from '../../src/components/common/DownloadReportButton';
import { ReportHistory } from '../../src/components/common/ReportHistory';
import '../../src/app/globals.css';

sessionStorage.setItem('voxready_access_token', 'test-token');
createRoot(document.getElementById('root')!).render(window.location.search.includes('history')
  ? <ReportHistory clientId="client-1" spokespersonId="person-1" spokespersonName="Ana Torres" />
  : <DownloadReportButton sessionId="test-session" />);
