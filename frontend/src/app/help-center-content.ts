/** Help-center content for the RD Income Limit Package Generator. */

export type HelpBlock =
  | { t: 'p'; text: string }
  | { t: 'h'; text: string }
  | { t: 'ol' | 'ul'; items: string[] }
  | { t: 'tip'; text: string }
  | { t: 'table'; head: string[]; rows: string[][] };

export interface HelpGroup {
  id: string;
  title: string;
}

export interface HelpArticle {
  id: string;
  title: string;
  /** Id of the {@link HelpGroup} this article lives in. */
  group: string;
  blocks: HelpBlock[];
}

export interface ReleaseNote {
  version: string;
  date: string;
  items: string[];
}

export const HELP_GROUPS: HelpGroup[] = [
  { id: 'start', title: 'Getting Started' },
  { id: 'buildings', title: 'Building & Voyager Mapping' },
  { id: 'income', title: 'Income Limits & Package' },
  { id: 'trouble', title: 'Troubleshooting' },
];

/** Articles listed on the Help home page, in order. */
export const HOME_ARTICLE_IDS = [
  'how-to-use',
  'package-process',
  'list-buildings',
  'fetch-county',
  'map-voyager',
  'populate',
  'generate',
];

export const HELP_ARTICLES: HelpArticle[] = [
  {
    id: 'how-to-use',
    title: 'How to Use This Tool',
    group: 'start',
    blocks: [
      {
        t: 'p',
        text:
          'This tool imports compliance buildings, fills county and HUD fields, maps Voyager RD filter values, assigns RD income ' +
          'limit codes, loads 2020–2026 limits, and exports a Voyager SQL package (.pkg). Work through the four steps in the Package ' +
          'Process bar at the top.',
      },
      {
        t: 'ol',
        items: [
          'List Buildings — import compliance workbooks or add rows manually, then click Next when buildings are in the table.',
          'Fetch County & Map Voyager — click Next to look up county/HUD data and map Voyager filters to RD codes (both run automatically on this step).',
          'Populate Template — click Next to load 2020–2026 income limits; preview by RD Code, then click Next again.',
          'Generate Package — enter Case ID, Created By, Client Name, and Creation Date, then click Generate Package → to download the .pkg file. Use Home when you are done to start a new package.',
        ],
      },
      {
        t: 'tip',
        text: 'Master workbooks download from SharePoint on first use. Sign in to Microsoft 365 on this PC.',
      },
    ],
  },
  {
    id: 'package-process',
    title: 'Package Process (step bar)',
    group: 'start',
    blocks: [
      {
        t: 'p',
        text:
          'The Package Process bar shows four steps: List Buildings, Fetch County & Map Voyager, Populate Template, and Generate Package. ' +
          'Green checkmarks mark steps you have already passed. You can click a completed step to go back; data and messages for that step are restored.',
      },
      {
        t: 'ul',
        items: [
          'Next — moves forward when the current step is complete (for example, at least one building listed on step 1).',
          'Back — returns to the previous step without losing your work.',
          'On step 2, Next also starts county/HUD lookup and Voyager mapping if they have not run yet.',
          'On step 3, Next runs Populate Template if income limit data is not loaded yet.',
        ],
      },
    ],
  },
  {
    id: 'workflow',
    title: 'Workflow Overview',
    group: 'start',
    blocks: [
      { t: 'p', text: 'List Buildings → Fetch County & Map Voyager → Populate Template → Generate Package. Use the bottom bar: Back, Next, and Home.' },
      { t: 'p', text: 'Check the building table after step 2 and the income limit preview after step 3 before you generate the package.' },
      {
        t: 'tip',
        text: 'Several metro areas? On Populate Template, use the RD Code dropdown above the table to preview one code at a time.',
      },
    ],
  },
  {
    id: 'building-table',
    title: 'Building / County Table',
    group: 'buildings',
    blocks: [
      { t: 'p', text: 'Each imported building is one row. You can click a cell to correct a value.' },
      {
        t: 'table',
        head: ['Column', 'Meaning'],
        rows: [
          ['Address', 'Street address.'],
          ['City', 'City.'],
          ['State Code', 'Two-letter state (example: CA).'],
          ['ZIP', 'ZIP code.'],
          ['County Name', 'County for the property.'],
          ['County Town', 'Town name used for mapping (the tool may fill this for you).'],
          ['HUD Area Name', 'HUD area for the address.'],
          ['Voyager HUD Area', 'Name used in Voyager (from Filter.xlsx).'],
          ['RD Code', 'Eight-character RD prefix code that selects this building’s income limits.'],
        ],
      },
      {
        t: 'p',
        text: 'Use the State and RD Code dropdowns and the Search box above the table to narrow the list.',
      },
    ],
  },
  {
    id: 'list-buildings',
    title: 'List Building Details',
    group: 'buildings',
    blocks: [
      {
        t: 'p',
        text:
          'Click List Building Details and choose your compliance workbooks (.xlsx, .xls) or a .zip of a folder. ' +
          'Each workbook must contain a “Building Info” sheet with Building Address, City, State and ZIP.',
      },
      { t: 'p', text: 'When the import finishes the banner shows “Buildings Listed.” and the rows appear in the table.' },
    ],
  },
  {
    id: 'fetch-county',
    title: 'Fetch County / HUD',
    group: 'buildings',
    blocks: [
      {
        t: 'p',
        text: 'Looks up the county and HUD area for every building from the web and fills the table.',
      },
      {
        t: 'ul',
        items: [
          'Wait until the status bar says the task is complete.',
          'If a HUD field stays blank, check the address or type the value into the table.',
        ],
      },
    ],
  },
  {
    id: 'map-voyager',
    title: 'Map Voyager (Filter)',
    group: 'buildings',
    blocks: [
      {
        t: 'p',
        text: 'Sets the Voyager HUD Area and the RD Code for each row using the SharePoint RD Filter Sheet.',
      },
      {
        t: 'ul',
        items: [
          'NOT FOUND — fix the county, city or County Town, then click Map Voyager (Filter) again.',
          'After mapping, the RD Code filter shows only unique buildings by default.',
        ],
      },
    ],
  },
  {
    id: 'populate',
    title: 'Populate Template',
    group: 'income',
    blocks: [
      {
        t: 'p',
        text:
          'On the Income Limits & Package tab, Populate Template loads the 2020–2026 RD income limits from the ' +
          'consolidated master for your mapped buildings.',
      },
      {
        t: 'ul',
        items: [
          'Pick an RD Code from the dropdown to preview the limit rows for that code.',
          'Cross-check the amounts against your PDF once before generating the package.',
        ],
      },
    ],
  },
  {
    id: 'rent-table',
    title: 'Reading the Income Limit Table',
    group: 'income',
    blocks: [
      {
        t: 'p',
        text: 'The table lists one row per year with the effective and expiration dates, the metro area and the income limits by household size.',
      },
      {
        t: 'table',
        head: ['Column', 'Meaning'],
        rows: [['1 Person Limit … 8 Person Limit', 'Income limit for a household of that size (CLIMIT1 … CLIMIT8).']],
      },
      { t: 'p', text: 'The header row stays in place while you scroll. Scroll sideways to see every column.' },
    ],
  },
  {
    id: 'generate',
    title: 'Generate Package',
    group: 'income',
    blocks: [
      {
        t: 'p',
        text: 'Creates and downloads ss_RD_Insert_Income_Limits.pkg with the wlinclimit / wlinclimitdet rows for Voyager.',
      },
      {
        t: 'ul',
        items: [
          'If the tool says to run Populate first, click Populate Template and try again.',
          'Sections that cannot be exported are reported in the warning banner.',
        ],
      },
    ],
  },
  {
    id: 'clear-list',
    title: 'Clear List',
    group: 'income',
    blocks: [
      { t: 'p', text: 'Clear List erases all building and income limit data from the current session so you can start over.' },
    ],
  },
  {
    id: 'messages',
    title: 'When Something Looks Wrong',
    group: 'trouble',
    blocks: [
      {
        t: 'table',
        head: ['What you see', 'What to do'],
        rows: [
          ['NOT FOUND', 'Fix county, city or County Town, then click Map Voyager (Filter) again.'],
          ['DUPLICATE INC LIMIT (yellow row)', 'Two buildings share the same RD Code. Fix the mapping before exporting.'],
          ['Blank HUD fields', 'Check the address, run Fetch County / HUD again, or type the missing value in the table.'],
          ['“Run Populate Template first”', 'Click Populate Template on the Income Limits & Package tab, then try again.'],
          ['API offline (status bar)', 'The backend service is not running. Start it and refresh the page.'],
        ],
      },
    ],
  },
];

export const RELEASE_NOTES: ReleaseNote[] = [
  {
    version: 'Current',
    date: '18-Dec-2026',
    items: [
      'New four-step Package Process bar: List Buildings → Fetch County & Map Voyager → Populate Template → Generate Package (green checks for completed steps).',
      'Bottom navigation: Back, Next (advances when the step is complete), and Home on the last step to start a new package.',
      'Next automatically runs county/HUD fetch and Voyager mapping on step 2, and Populate Template on step 3, when you reach those steps for the first time.',
      'List Buildings: List Building Details and + Add building on the bottom bar; toast notification when import succeeds; address-focused table on step 1.',
      'Fetch County & Map Voyager: single wizard step; county lookup then Voyager RD filter mapping run in sequence.',
      'Populate Template: full income limit table with RD Code preview on step 3.',
      'Generate Package: enter Case ID, Created By, Client Name, and Creation Date on the page (MM/DD/YYYY calendar); Generate Package → downloads the .pkg file.',
      'Cleaner shell: header tabs, KPI cards, and breadcrumbs removed; help-only header; session status text shown only during jobs.',
      'Help center and Release Updates revised for the wizard workflow.',
    ],
  },
  {
    version: '09-Dec-2026 — Help & CM styling',
    date: '09-Dec-2026',
    items: [
      'Help center window with search and release notes.',
      'Compliance Manager look and feel, header and Yardi V logo.',
      'Readable income limit headings (for example “1 Person Limit”) with a fixed header row.',
      'State and RD Code filters next to the search box on the building table.',
    ],
  },
];
