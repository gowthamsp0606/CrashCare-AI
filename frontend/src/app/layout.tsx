import type { Metadata } from 'next';
import { Inter } from 'next/font/google';
import './globals.css';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: 'CrashCare AI — Emergency Response Intelligence',
  description:
    'AI-powered injury-aware emergency response, multi-source accident evidence fusion, capability-first ambulance matching, and trauma hospital coordination platform.',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className={`${inter.className} antialiased text-deep-navy bg-[#F6F9FB]`}>
        {children}
      </body>
    </html>
  );
}
