#!/usr/intel/pkgs/python3/3.13.2/bin/python3
"""
Netbatch Status Viewer GUI
===========================

A professional GUI application for viewing and analyzing Netbatch status data.

Author: Shyam Sunder Kushwaha
Email: shyam.sunder.kushwaha@intel.com
Date: November 2, 2025
Version: 1.0
"""

import UsrIntel.R1

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import sys
import os
import logging
import subprocess
import tempfile
import threading
import http.server
import socketserver
import webbrowser
from typing import Optional, Dict, List, Any
from datetime import datetime
import pandas as pd

from parse_nbstatus import parse_nbstatus_xml, parse_nbstatus_live

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('netbatch_viewer_gui.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class NetbatchViewerGUI:
    """Main GUI application for Netbatch Status Viewer."""
    def __init__(self, root: tk.Tk):
        """Initialize the GUI application."""
        self.root = root
        self.df: Optional[pd.DataFrame] = None
        self.filtered_df: Optional[pd.DataFrame] = None
        self.current_file: Optional[str] = None
        # Filter state
        self.filters = {
            'block': tk.StringVar(value="All Blocks"),
            'config': tk.StringVar(value="All Configs"),
            'status': tk.StringVar(value="All Status"),
            'search': tk.StringVar(value=""),
            'jobs_only': tk.BooleanVar(value=True)
        }
        # Auto-refresh settings - must be initialized before create_toolbar()
        self.auto_refresh_job = None
        self.refresh_interval = tk.StringVar(value='Off')
        self.setup_window()
        self.create_menu()
        self.create_toolbar()
        self.create_main_area()
        self.create_status_bar()
        logger.info("Netbatch Viewer GUI initialized")

    def setup_window(self):
        """Configure the main window."""
        self.root.title("Netbatch Status Viewer")
        self.root.geometry("1400x900")
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Title.TLabel', font=('Arial', 12, 'bold'))
        style.configure('Header.TLabel', font=('Arial', 10, 'bold'))
        style.configure('Treeview', font=('Arial', 11), rowheight=25)
        style.configure('Treeview.Heading', font=('Arial', 11, 'bold'))
        # Configure grid - only main area (row 1) should expand
        self.root.grid_rowconfigure(0, weight=0)  # Toolbar - fixed height
        self.root.grid_rowconfigure(1, weight=1)  # Main area - expandable
        self.root.grid_rowconfigure(2, weight=0)  # Status bar - fixed height
        self.root.grid_columnconfigure(0, weight=1)
    def create_menu(self):
        """Create the menu bar."""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Load XML File...", command=self.load_file, accelerator="Ctrl+O")
        file_menu.add_command(label="Refresh Data", command=self.refresh_view, accelerator="Ctrl+L")
        file_menu.add_separator()
        file_menu.add_command(label="Export to CSV...", command=self.export_to_csv, accelerator="Ctrl+E")
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.quit, accelerator="Ctrl+Q")
        # View menu
        view_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="View", menu=view_menu)
        view_menu.add_command(label="Refresh", command=self.refresh_view, accelerator="F5")
        view_menu.add_command(label="Clear Filters", command=self.clear_filters, accelerator="Ctrl+L")
        # Help menu
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="About", command=self.show_about)
        # Bind keyboard shortcuts
        self.root.bind('<Control-o>', lambda e: self.load_file())
        self.root.bind('<Control-l>', lambda e: self.refresh_view())
        self.root.bind('<Control-e>', lambda e: self.export_to_csv())
        self.root.bind('<Control-q>', lambda e: self.root.quit())
        self.root.bind('<Control-r>', lambda e: self.clear_filters())
        self.root.bind('<F5>', lambda e: self.refresh_view())
    def create_toolbar(self):
        """Create the toolbar with action buttons."""
        toolbar = ttk.Frame(self.root, relief=tk.RAISED, borderwidth=1)
        toolbar.grid(row=0, column=0, sticky='ew', padx=0, pady=0)
        # Load buttons - compact
        ttk.Button(toolbar, text="Load", command=self.load_file, width=8).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Refresh", command=self.refresh_view, width=8).pack(side=tk.LEFT, padx=2)
        # Auto-refresh dropdown
        ttk.Label(toolbar, text="Auto-refresh:", font=('Arial', 11)).pack(side=tk.LEFT, padx=(10, 2))
        refresh_options = ['Off', '10s', '30s', '1m', '5m', '10m', '30m']
        self.refresh_combo = ttk.Combobox(toolbar, textvariable=self.refresh_interval, 
                                         values=refresh_options, state='readonly', width=8, font=('Arial', 11))
        self.refresh_combo.pack(side=tk.LEFT, padx=2)
        self.refresh_combo.bind('<<ComboboxSelected>>', self.on_refresh_interval_changed)
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=3)
        # Filter controls - more compact
        ttk.Label(toolbar, text="Config:", font=('Arial', 12)).pack(side=tk.LEFT, padx=(2, 1))
        self.config_combo = ttk.Combobox(toolbar, textvariable=self.filters['config'], 
                                         width=40, state='readonly', font=('Arial', 12))
        self.config_combo.pack(side=tk.LEFT, padx=2)
        self.config_combo.bind('<<ComboboxSelected>>', lambda e: self.on_config_changed())
        ttk.Label(toolbar, text="Block:", font=('Arial', 12)).pack(side=tk.LEFT, padx=(2, 1))
        self.block_combo = ttk.Combobox(toolbar, textvariable=self.filters['block'], 
                                         width=20, state='readonly', font=('Arial', 12))
        self.block_combo.pack(side=tk.LEFT, padx=2)
        self.block_combo.bind('<<ComboboxSelected>>', lambda e: self.on_block_changed())
        ttk.Label(toolbar, text="Status:", font=('Arial', 12)).pack(side=tk.LEFT, padx=(2, 1))
        self.status_combo = ttk.Combobox(toolbar, textvariable=self.filters['status'], 
                                         width=20, state='readonly', font=('Arial', 12))
        self.status_combo.pack(side=tk.LEFT, padx=2)
        self.status_combo.bind('<<ComboboxSelected>>', lambda e: self.apply_filters())
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=3)
        # Search - more compact
        ttk.Label(toolbar, text="Search:", font=('Arial', 12)).pack(side=tk.LEFT, padx=(2, 1))
        search_entry = ttk.Entry(toolbar, textvariable=self.filters['search'], width=18, font=('Arial', 12))
        search_entry.pack(side=tk.LEFT, padx=2)
        self.filters['search'].trace('w', lambda *args: self.apply_filters())
        # Jobs only checkbox
        ttk.Checkbutton(toolbar, text="Jobs Only", 
                       variable=self.filters['jobs_only'],
                       command=self.apply_filters).pack(side=tk.LEFT, padx=5)

        # Clear filters button
        ttk.Button(toolbar, text="Clear", command=self.clear_filters, width=8).pack(side=tk.LEFT, padx=10)
    def create_main_area(self):
        """Create the main content area with notebook tabs."""
        self.notebook = ttk.Notebook(self.root)
        self.notebook.grid(row=1, column=0, sticky='nsew', padx=0, pady=0)
        self.create_tasks_tab()
        self.create_analytics_tab()
        self.create_details_tab()
    def create_tasks_tab(self):
        """Create the tasks table tab."""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Tasks Table")
        tree_frame = ttk.Frame(frame)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical")
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal")
        columns = ('TaskID', 'TaskName', 'Config', 'Block', 'Design', 'Stage', 
                  'Status', 'Duration', 'Started', 'NBClass', 'NBQSlot', 'WorkAreaPercentUsed')
        self.tree = ttk.Treeview(tree_frame, columns=columns, show='headings',
                                yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.config(command=self.tree.yview)
        hsb.config(command=self.tree.xview)
        column_widths = {
            'TaskID': 20, 'TaskName': 220, 'Config': 150, 'Block': 80, 'Design': 80,
            'Stage': 80, 'Status': 80, 'Duration': 80, 'Started': 80,
            'NBClass': 80, 'NBQSlot': 80, 'WorkAreaPercentUsed': 10
        }
        for col in columns:
            self.tree.heading(col, text=col, command=lambda c=col: self.sort_column(c))
            self.tree.column(col, width=column_widths.get(col, 100))
        self.tree.grid(row=0, column=0, sticky='nsew')
        vsb.grid(row=0, column=1, sticky='ns')
        hsb.grid(row=1, column=0, sticky='ew')
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        self.tree.bind('<Double-Button-1>', self.show_task_details)
        # Comprehensive status color scheme
        self.status_colors = {
            "Completed": "#4CAF50",            # Green
            "Completed (failures)": "#FF9800", # Orange  
            "Canceled/Stopped": "#F44336",     # Red
            "Running": "#2196F3",              # Blue
            "Skipped": "#9C27B0",              # Purple
            "Not Running": "#9E9E9E",          # Gray
            "Loaded": "#FFEB3B",               # Yellow
            "Force Completed": "#2E7D32",      # Dark Green
            "ExitStatus1 (1)": "#6D4C41",      # Brown
            "ExitStatus2 (2)": "#D32F2F",      # Dark Red
            "ExitStatus3 (3)": "#F8BBD0",      # Pink
            "ExitStatus5 (5)": "#827717"       # Olive
        }
        # Configure all status tags with colors
        for status, color in self.status_colors.items():
            # Determine if we need white text for dark backgrounds
            dark_backgrounds = ["#F44336", "#2E7D32", "#6D4C41", "#D32F2F", "#827717"]
            text_color = "white" if color in dark_backgrounds else "black"
            self.tree.tag_configure(status, background=color, foreground=text_color)
        # Legacy compatibility tags
        self.tree.tag_configure('PASSED', background='#4CAF50')
        self.tree.tag_configure('FAILED', background='#F44336', foreground='white') 
        self.tree.tag_configure('RUNNING', background='#2196F3', foreground='white')
        self.tree.tag_configure('PENDING', background='#FFEB3B')
        self.tree.tag_configure('EXIT', background='#D32F2F', foreground='white')
        self.tree.tag_configure('Fail', background='#FF9800', foreground='white')
        self.tree.tag_configure('DONE', background='#4CAF50')
        # Map original Netbatch statuses to display statuses
        self.netbatch_to_display_status = {
            'Completed': 'Completed',
            'Running': 'Running', 
            'Canceled': 'Canceled/Stopped',
            'Skipped': 'Skipped',
            'Loaded': 'Loaded',
            'Force Completed': 'Force Completed',
            'Wait': 'Not Running',
            'Rerun Wait': 'Not Running',
            'Finished': 'Completed'
        }
    def create_analytics_tab(self):
        """Create the analytics tab."""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Analytics")
        canvas = tk.Canvas(frame)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        self.analytics_frame = ttk.Frame(canvas)
        self.analytics_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=self.analytics_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        ttk.Label(self.analytics_frame, text="Load data to view analytics", 
                 style='Title.TLabel').pack(pady=20)
    def create_details_tab(self):
        """Create the details tab."""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Task Details")
        text_frame = ttk.Frame(frame)
        text_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        vsb = ttk.Scrollbar(text_frame, orient="vertical")
        self.details_text = tk.Text(text_frame, wrap=tk.WORD, 
                                   yscrollcommand=vsb.set,
                                   font=('Courier', 10))
        vsb.config(command=self.details_text.yview)
        self.details_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.details_text.insert('1.0', "Double-click a task in the table to view details")
        self.details_text.config(state=tk.DISABLED)
    def create_status_bar(self):
        """Create the status bar."""
        self.status_bar = ttk.Label(self.root, text="Ready", relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.grid(row=2, column=0, sticky='ew', padx=0, pady=0)
    def load_file(self):
        """Load XML file."""
        filename = filedialog.askopenfilename(
            title="Select Netbatch XML File",
            filetypes=[("XML files", "*.xml"), ("All files", "*.*")]
        )
        if filename:
            self.load_data_from_file(filename)
    def load_data_from_file(self, filename: str):
        """Load data from XML file."""
        try:
            self.update_status("Loading file...", "loading")
            self.root.config(cursor="watch")
            self.root.update()
            logger.info(f"Loading file: {filename}")
            self.df = parse_nbstatus_xml(filename)
            self.current_file = filename
            self.process_loaded_data()
            self.update_status(f"Loaded {len(self.df)} tasks from {os.path.basename(filename)}", "success")
            logger.info(f"Successfully loaded {len(self.df)} tasks")
        except Exception as e:
            logger.error(f"Error loading file: {e}", exc_info=True)
            messagebox.showerror("Error", f"Failed to load file:\n{str(e)}")
            self.update_status("Error loading file", "error")
        finally:
            self.root.config(cursor="")
    def load_live_data(self):
        """Load data from live nbstatus command."""
        try:
            self.update_status("Executing nbstatus command...", "loading")
            self.root.config(cursor="watch")
            self.root.update()
            logger.info("Loading live nbstatus data")
            self.df = parse_nbstatus_live()
            self.current_file = "Live nbstatus"
            self.process_loaded_data()
            self.update_status(f"Loaded {len(self.df)} tasks from live nbstatus", "success")
            logger.info(f"Successfully loaded {len(self.df)} tasks from live nbstatus")
        except Exception as e:
            logger.error(f"Error loading live data: {e}", exc_info=True)
            messagebox.showerror("Error", f"Failed to load live data:\n{str(e)}")
            self.update_status("Error loading live data", "error")
        finally:
            self.root.config(cursor="")
    def process_loaded_data(self):
        """Process the loaded DataFrame."""
        if self.df is None:
            return
        # Store current filter values before updating
        current_block = self.filters['block'].get()
        current_config = self.filters['config'].get()
        current_status = self.filters['status'].get()
        current_search = self.filters['search'].get()
        current_jobs_only = self.filters['jobs_only'].get()
        # Add derived columns for easier display using pd.concat to avoid fragmentation
        new_columns = {}
        if 'CA_block' in self.df.columns:
            new_columns['Block'] = self.df['CA_block']
        if 'CA_configid' in self.df.columns:
            new_columns['Config'] = self.df['CA_configid']
        if 'CA_design' in self.df.columns:
            new_columns['Design'] = self.df['CA_design']
        if 'Task' in self.df.columns:
            new_columns['TaskName'] = self.df['Task']
        if 'CA_stagename' in self.df.columns:
            new_columns['Stage'] = self.df['CA_stagename']
        if 'CA_nb_class' in self.df.columns:
            new_columns['NBClass'] = self.df['CA_nb_class']
        if 'CA_nb_qslot' in self.df.columns:
            new_columns['NBQSlot'] = self.df['CA_nb_qslot']
        # TaskID is the index, create a column for display
        new_columns['TaskID'] = self.df.index
        # Add all new columns at once using concat
        import pandas as pd
        if new_columns:
            self.df = pd.concat([self.df, pd.DataFrame(new_columns, index=self.df.index)], axis=1)

        # Apply smart status determination logic
        self._apply_smart_status_logic()
        self.update_filter_dropdowns()
        self.apply_filters()
        self.update_analytics()


    def _apply_smart_status_logic(self):
        """Apply intelligent status determination based on ExitStatus and FailedJobs."""
        if self.df is None or self.df.empty:
            return
        # Create a copy of original status for reference
        if 'OriginalStatus' not in self.df.columns:
            self.df['OriginalStatus'] = self.df['Status'].copy()
        # Apply smart status logic
        def determine_smart_status(row):
            original_status = row.get('Status', '')
            exit_status = row.get('ExitStatus', None)
            failed_jobs = row.get('FailedJobs', 0)
            skipped_jobs = row.get('SkippedJobs', 0)
            # Convert numeric fields, handle empty/None values
            try:
                exit_status = int(exit_status) if exit_status not in [None, '', 'N/A'] else None
            except (ValueError, TypeError):
                exit_status = None
            try:
                failed_jobs = int(failed_jobs) if failed_jobs not in [None, '', 'N/A'] else 0
            except (ValueError, TypeError):
                failed_jobs = 0
            try:
                skipped_jobs = int(skipped_jobs) if skipped_jobs not in [None, '', 'N/A'] else 0
            except (ValueError, TypeError):
                skipped_jobs = 0
            # Map original status to display status first
            # Map original status to display status first
            display_status = self.netbatch_to_display_status.get(original_status, original_status)
            # Preserve certain final statuses without applying smart logic
            preserve_statuses = ['Force Completed', 'Canceled', 'Finished']
            if original_status in preserve_statuses:
                return display_status
            # Smart status determination logic:
            # 1. Check for SkippedJobs = 1, set status to "Skipped"
            if skipped_jobs == 1:
                return 'Skipped'
            # 2. If ExitStatus is available and non-zero, prioritize ExitStatus display
            if exit_status is not None and exit_status != 0:
                # Map specific ExitStatus codes to display categories
                if exit_status == 1:
                    return 'ExitStatus1 (1)'
                elif exit_status == 2:
                    return 'ExitStatus2 (2)'
                elif exit_status == 3:
                    return 'ExitStatus3 (3)'
                elif exit_status == 5:
                    return 'ExitStatus5 (5)'
                else:
                    # For other non-zero exit status, use generic failed category
                    return 'Canceled/Stopped'
            # 3. If ExitStatus is not available or is zero, check for other conditions
            if exit_status is None or exit_status == 0:
                # If Status is Completed but FailedJobs > 0, mark as "Completed (failures)"
                if display_status == 'Completed' and failed_jobs > 0:
                    return 'Completed (failures)'
                # Otherwise use mapped display status
                return display_status
            # Default: return display status
            return display_status

        # Apply the smart status logic to create new Status column
        self.df['Status'] = self.df.apply(determine_smart_status, axis=1)
        # Log some examples of status changes
        changed_count = (self.df['Status'] != self.df['OriginalStatus']).sum()
        if changed_count > 0:
            logger.info(f"Smart status logic applied: {changed_count} tasks had status updated")

    def update_filter_dropdowns(self):
        """Update filter dropdown values and restore previous selections."""
        if self.df is None:
            return
        # Get current filter values (will be preserved from process_loaded_data)
        current_block = self.filters['block'].get()
        current_config = self.filters['config'].get()
        current_status = self.filters['status'].get()
        blocks = ['All Blocks'] + sorted(self.df['Block'].dropna().unique().tolist())
        self.block_combo['values'] = blocks
        # Restore previous block selection if it still exists in new data
        if current_block and current_block in blocks:
            self.filters['block'].set(current_block)
        else:
            self.filters['block'].set('All Blocks')
        configs = ['All Configs'] + sorted(self.df['Config'].dropna().unique().tolist())
        self.config_combo['values'] = configs
        # Restore previous config selection if it still exists in new data
        if current_config and current_config in configs:
            self.filters['config'].set(current_config)
        else:
            self.filters['config'].set('All Configs')
        statuses = ['All Status'] + sorted(self.df['Status'].dropna().unique().tolist())
        self.status_combo['values'] = statuses
        # Restore previous status selection if it still exists in new data
        if current_status and current_status in statuses:
            self.filters['status'].set(current_status)
        else:
            self.filters['status'].set('All Status')

    def on_config_changed(self):
        """Handle config selection change - update block dropdown to show only relevant blocks."""
        if self.df is None:
            return
        
        selected_config = self.filters['config'].get()
        
        if selected_config == 'All Configs':
            # Show all blocks
            blocks = ['All Blocks'] + sorted(self.df['Block'].dropna().unique().tolist())
        else:
            # Filter blocks based on selected config
            filtered_df = self.df[self.df['Config'] == selected_config]
            blocks = ['All Blocks'] + sorted(filtered_df['Block'].dropna().unique().tolist())
        
        # Update block dropdown
        current_block = self.filters['block'].get()
        self.block_combo['values'] = blocks
        
        # Reset block selection if current block is not in the new list
        if current_block not in blocks:
            self.filters['block'].set('All Blocks')
        
        # Apply filters
        self.apply_filters()
    
    def on_block_changed(self):
        """Handle block selection change - just apply filters."""
        self.apply_filters()
    def apply_filters(self):
        """Apply filters to the data."""
        if self.df is None:
            return
        # Start with full dataset
        filtered = self.df.copy()
        # Apply filters in sequence
        # 1. Jobs Only filter - only show tasks where flow=apr_fc AND TaskName is not empty
        if self.filters['jobs_only'].get():
            if 'CA_flow' in filtered.columns:
                filtered = filtered[
                    (filtered['CA_flow'] == 'apr_fc') & 
                    (filtered['TaskName'].notna()) & 
                    (filtered['TaskName'] != '')
                ]
        # 2. Config filter (applied first for cascade)
        config = self.filters['config'].get()
        if config != 'All Configs':
            filtered = filtered[filtered['Config'] == config]
        
        # 3. Block filter (applied after config for cascade)
        block = self.filters['block'].get()
        if block != 'All Blocks':
            filtered = filtered[filtered['Block'] == block]
        
        # 4. Status filter
        status = self.filters['status'].get()
        
        if status != 'All Status':
            filtered = filtered[filtered['Status'] == status]
        # 5. Search filter (applied last to search within filtered results)
        search = self.filters['search'].get().strip()
        if search:
            # Search across multiple columns
            mask = (
                filtered['TaskID'].astype(str).str.contains(search, case=False, na=False) |
                filtered['Block'].astype(str).str.contains(search, case=False, na=False) |
                filtered['Config'].astype(str).str.contains(search, case=False, na=False) |
                filtered['Design'].astype(str).str.contains(search, case=False, na=False) |
                filtered['TaskName'].astype(str).str.contains(search, case=False, na=False)
            )
            filtered = filtered[mask]
        self.filtered_df = filtered
        self.populate_table()
        # Update status
        self.update_status(f"Showing {len(filtered)} of {len(self.df)} tasks", "info")

    def populate_table(self):
        """Populate the table with filtered data."""
        for item in self.tree.get_children():
            self.tree.delete(item)
        if self.filtered_df is None or self.filtered_df.empty:
            return
        for idx, row in self.filtered_df.iterrows():
            values = (
                row.get('TaskID', ''),
                row.get('TaskName', ''),
                row.get('Config', ''),
                row.get('Block', ''),
                row.get('Design', ''),
                row.get('Stage', ''),
                row.get('Status', ''),
                row.get('Duration', ''),
                row.get('Started', ''),
                row.get('NBClass', ''),
                row.get('NBQSlot', ''),\
                row.get('WorkAreaPercentUsed', '')
            )
            status = row.get('Status', '')
            # Use the status directly as a tag if it exists in our color scheme
            valid_status_tags = list(self.status_colors.keys()) + ['PASSED', 'FAILED', 'RUNNING', 'PENDING', 'EXIT', 'Fail', 'DONE']
            tags = (status,) if status in valid_status_tags else ()
            self.tree.insert('', tk.END, values=values, tags=tags)
    def update_analytics(self):
        """Update analytics display."""
        for widget in self.analytics_frame.winfo_children():
            widget.destroy()
        if self.df is None or self.df.empty:
            ttk.Label(self.analytics_frame, text="No data loaded", 
                     style='Title.TLabel').pack(pady=20)
            return
        ttk.Label(self.analytics_frame, text="Analytics Dashboard", 
                 style='Title.TLabel').pack(pady=10)
        overview_frame = ttk.LabelFrame(self.analytics_frame, text="Overview", padding=10)
        overview_frame.pack(fill=tk.X, padx=10, pady=5)
        total_tasks = len(self.df)
        ttk.Label(overview_frame, text=f"Total Tasks: {total_tasks}", 
                 font=('Arial', 11, 'bold')).pack(anchor='w', pady=2)
        if 'Status' in self.df.columns:
            status_frame = ttk.LabelFrame(self.analytics_frame, text="Status Distribution", padding=10)
            status_frame.pack(fill=tk.X, padx=10, pady=5)
            status_counts = self.df['Status'].value_counts()
            for status, count in status_counts.items():
                percentage = (count / total_tasks) * 100
                ttk.Label(status_frame, 
                         text=f"{status}: {count} ({percentage:.1f}%)",
                         font=('Arial', 10)).pack(anchor='w', pady=2)
        if 'Block' in self.df.columns:
            block_frame = ttk.LabelFrame(self.analytics_frame, text="Top Blocks", padding=10)
            block_frame.pack(fill=tk.X, padx=10, pady=5)
            block_counts = self.df['Block'].value_counts().head(10)
            for block, count in block_counts.items():
                ttk.Label(block_frame, 
                         text=f"{block}: {count} tasks",
                         font=('Arial', 10)).pack(anchor='w', pady=2)
        if 'CA_jobcommand' in self.df.columns:
            job_frame = ttk.LabelFrame(self.analytics_frame, text="Job Statistics", padding=10)
            job_frame.pack(fill=tk.X, padx=10, pady=5)
            has_job = self.df['CA_jobcommand'].notna() & (self.df['CA_jobcommand'] != '')
            job_count = has_job.sum()
            no_job_count = (~has_job).sum()
            ttk.Label(job_frame, 
                     text=f"Tasks with Jobs: {job_count}",
                     font=('Arial', 10)).pack(anchor='w', pady=2)
            ttk.Label(job_frame, 
                     text=f"Tasks without Jobs: {no_job_count}",
                     font=('Arial', 10)).pack(anchor='w', pady=2)
    def show_task_details(self, event):
        """Show detailed information for selected task in a popup window with action buttons."""
        print("DEBUG: show_task_details called")
        selection = self.tree.selection()
        if not selection:
            print("DEBUG: No selection")
            return
        item = self.tree.item(selection[0])
        task_id = item['values'][0]
        # Convert task_id to string for comparison (TaskID in df is stored as string)
        task_id = str(task_id)
        print(f"DEBUG: Selected TaskID: {task_id} (type: {type(task_id).__name__})")
        if self.df is None:
            print("DEBUG: df is None")
            return
        # Get task data from full dataset (not filtered_df)
        task_data = self.df[self.df['TaskID'] == task_id]
        if task_data.empty:
            print(f"DEBUG: Task {task_id} not found in dataframe")
            return
        print(f"DEBUG: Found task data, creating popup window")
        task = task_data.iloc[0]
        # Create popup window
        popup = tk.Toplevel(self.root)
        popup.title(f"Task Actions - {task_id}")
        popup.geometry("900x750")
        # Create main container
        main_frame = ttk.Frame(popup)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        # Title
        title_label = ttk.Label(main_frame, 
                               text=f"Task: {task_id} - {task.get('TaskName', 'N/A')}", 
                               font=('Arial', 14, 'bold'))
        title_label.pack(pady=(0, 10))
        # Subtitle with status
        status = task.get('Status', 'N/A')
        subtitle = ttk.Label(main_frame, 
                            text=f"Status: {status} | Config: {task.get('Config', 'N/A')} | Block: {task.get('Block', 'N/A')}",
                            font=('Arial', 10))
        subtitle.pack(pady=(0, 15))
        # Buttons frame
        button_frame = ttk.LabelFrame(main_frame, text="Actions", padding=15)
        button_frame.pack(fill=tk.X, pady=(0, 10))
        # Create 4 buttons vertically stacked
        buttons_info = [
            ("Job Details", lambda: self.show_job_details(task, popup)),
            ("Open Ward", lambda: self.open_ward(task)),
            ("Open Log", lambda: self.open_log(task)),
            ("Open NDM", lambda: self.open_ndm(task)),
            ("Open Report Dir", lambda: self.open_report_dir(task)),
            ("Open Stage CSV", lambda: self.open_stage_csv(task)),
            ("Open Log Viewer", lambda: self.open_log_viewer(task)),
            ("View QOR Data", lambda: self.view_qor_data(task)),
            ("Open NBflow GUI", lambda: self.open_nbflow_gui(task))
        ]
        for idx, (btn_text, btn_command) in enumerate(buttons_info):
            btn = ttk.Button(button_frame, text=btn_text, command=btn_command, width=30)
            btn.pack(pady=5, fill=tk.X)  # Vertical stacking        
        # Details frame with scrollbar
        details_frame = ttk.LabelFrame(main_frame, text="Task Information", padding=10)
        details_frame.pack(fill=tk.BOTH, expand=True)
        # Create scrolled text widget
        scrollbar = ttk.Scrollbar(details_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget = tk.Text(details_frame, wrap=tk.WORD, yscrollcommand=scrollbar.set,
                             font=('Courier', 9), height=15)
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=text_widget.yview)
        # Build details content
        details = f"""BASIC INFORMATION:
TaskID:          {task.get('TaskID', 'N/A')}
Status:          {task.get('Status', 'N/A')}
Block:           {task.get('Block', 'N/A')}
Config:          {task.get('Config', 'N/A')}
Design:          {task.get('Design', 'N/A')}
TaskName:        {task.get('TaskName', 'N/A')}

TIMING:
Started:         {task.get('Started', 'N/A')}
Duration:        {task.get('Duration', 'N/A')}

NETBATCH INFO:
NB Class:        {task.get('NBClass', 'N/A')}
NB QSlot:        {task.get('NBQSlot', 'N/A')}
NB Pool:         {task.get('CA_nb_pool', 'N/A')}
Flow:            {task.get('CA_flow', 'N/A')}
"""
        # Insert text (must insert BEFORE setting to DISABLED)
        text_widget.insert('1.0', details)
        text_widget.config(state=tk.DISABLED)
        # Bottom buttons
        bottom_frame = ttk.Frame(main_frame)
        bottom_frame.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(bottom_frame, text="Close", command=popup.destroy).pack(side=tk.RIGHT)
        # Center popup on parent window
        popup.transient(self.root)
        popup.update_idletasks()  # Make sure window is fully created
        popup.grab_set()
        print("DEBUG: Popup window with buttons created and displayed")
    def show_job_details(self, task, parent_window):
        """Show comprehensive job information from XML data."""
        details_window = tk.Toplevel(parent_window)
        details_window.title(f"Job Details - Task {task.get('TaskID', 'N/A')}")
        details_window.geometry("1000x800")
        # Create main frame with tabs
        notebook = ttk.Notebook(details_window)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        # Tab 1: Status & Summary
        status_frame = ttk.Frame(notebook, padding=10)
        notebook.add(status_frame, text="Status & Summary")
        # Tab 2: Technical Details  
        tech_frame = ttk.Frame(notebook, padding=10)
        notebook.add(tech_frame, text="Technical Details")
        # Tab 3: Custom Attributes
        custom_frame = ttk.Frame(notebook, padding=10)
        notebook.add(custom_frame, text="Custom Attributes")
        # Tab 4: All Fields (Raw XML Data)
        raw_frame = ttk.Frame(notebook, padding=10)
        notebook.add(raw_frame, text="All XML Fields")
        # Populate all tabs
        self._populate_status_tab(status_frame, task)
        self._populate_technical_tab(tech_frame, task)
        self._populate_custom_tab(custom_frame, task)
        self._populate_raw_tab(raw_frame, task)
        # Close button
        ttk.Button(details_window, text="Close", command=details_window.destroy).pack(pady=5)

    def _populate_status_tab(self, parent, task):
        """Populate the Status & Summary tab."""
        canvas = tk.Canvas(parent)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        # Status determination explanation
        status_explanation = ttk.LabelFrame(scrollable_frame, text="Status Determination Logic", padding=10)
        status_explanation.pack(fill=tk.X, pady=(0, 10))
        status_text = f"""STATUS ANALYSIS FOR TASK {task.get('TaskID', 'N/A')}:

Current Status: {task.get('Status', 'N/A')}
Exit Status: {task.get('ExitStatus', 'N/A')}

HOW STATUS IS DETERMINED:
1. Status Field: Comes directly from XML <Status> tag
   - Common values: Completed, Running, Pending, Failed, Suspended
2. Exit Status: Numeric code from <ExitStatus> tag  
   - 0: Success (all jobs completed successfully)
   - Negative values (e.g., -10): Various failure codes
   - Empty/N/A: Not yet completed or no exit code
3. Job Counts Analysis:
   - Total Jobs: {task.get('TotalJobs', 'N/A')}
   - Successful: {task.get('SuccessfulJobs', 'N/A')}
   - Failed: {task.get('FailedJobs', 'N/A')}
   - Skipped: {task.get('SkippedJobs', 'N/A')}
   - Running: {task.get('RunningJobs', 'N/A')}
4. Progress String: {task.get('Progress', 'N/A')}
   Format: WL=waiting_local; WR=waiting_remote; Run=running; Succ=successful; Fail=failed; Skip=skipped

INTERPRETATION:
- A task can be "Completed" but have a negative exit status if some jobs failed
- Exit Status -10 typically indicates job failures or resource issues
- Check FailedJobs count to see how many jobs within the task failed
"""
        status_label = tk.Text(status_explanation, height=22, wrap=tk.WORD, font=('Courier', 9))
        status_label.pack(fill=tk.BOTH, expand=True)
        status_label.insert('1.0', status_text)
        status_label.config(state=tk.DISABLED)
        # Key Information
        key_info = ttk.LabelFrame(scrollable_frame, text="Key Information", padding=10)
        key_info.pack(fill=tk.X, pady=(0, 10))
        key_fields = [
            ('Task ID', task.get('TaskID', 'N/A')),
            ('Task Name', task.get('Task', 'N/A')),
            ('Full ID', task.get('FullID', 'N/A')),
            ('User', task.get('User', 'N/A')),
            ('Status', task.get('Status', 'N/A')),
            ('Exit Status', task.get('ExitStatus', 'N/A')),
            ('Type', task.get('Type', 'N/A')),
            ('Duration', task.get('Duration', 'N/A')),
            ('Started', task.get('Started', 'N/A')),
            ('Finished', task.get('Finished', 'N/A')),
            ('Work Area', task.get('WorkArea', 'N/A')),
        ]
        for i, (label, value) in enumerate(key_fields):
            row_frame = ttk.Frame(key_info)
            row_frame.pack(fill=tk.X, pady=1)
            ttk.Label(row_frame, text=f"{label}:", width=15, font=('Arial', 9, 'bold')).pack(side=tk.LEFT)
            ttk.Label(row_frame, text=str(value), font=('Arial', 9)).pack(side=tk.LEFT, padx=(5, 0))
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _populate_technical_tab(self, parent, task):
        """Populate the Technical Details tab."""
        scrollbar = ttk.Scrollbar(parent)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget = tk.Text(parent, wrap=tk.WORD, yscrollcommand=scrollbar.set, font=('Courier', 9))
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=text_widget.yview)
        technical_info = f"""{'='*80}
TECHNICAL DETAILS FOR TASK {task.get('TaskID', 'N/A')}
{'='*80}

SCHEDULING & EXECUTION:
{'─'*50}
Scheduling Method:    {task.get('SchedulingMethod', 'N/A')}
Local QSlot:         {task.get('LocalQslot', 'N/A')}
Remote Queue:        {task.get('RemoteQueue', 'N/A')}
Weight:              {task.get('Weight', 'N/A')}

TIMING INFORMATION:
{'─'*50}
Submitted:           {task.get('Submitted', 'N/A')}
Started:             {task.get('Started', 'N/A')}
Finished:            {task.get('Finished', 'N/A')}
Duration:            {task.get('Duration', 'N/A')}
Last Update:         {task.get('LastUpdate', 'N/A')}
ETA:                 {task.get('ETA', 'N/A')}
Task Jobs Wait Time: {task.get('TaskJobsWaitTime', 'N/A')}
Times Restarted:     {task.get('TimesRestarted', 'N/A')}

RESOURCE USAGE:
{'─'*50}
Task STime:          {task.get('TaskSTime', 'N/A')} seconds
Task UTime:          {task.get('TaskUTime', 'N/A')} seconds  
Task WTime:          {task.get('TaskWTime', 'N/A')} seconds
Financial Cost:      ${task.get('TaskFinancialCost', 'N/A')}
Work Area % Used:    {task.get('WorkAreaPercentUsed', 'N/A')}% ({task.get('WorkAreaPercentUsedType', 'N/A')})

FILES & PATHS:
{'─'*50}
Configuration File:  {task.get('ConfigurationFile', 'N/A')}
Logfile:             {task.get('Logfile', 'N/A')}
Absolute Path:       {task.get('AbsolutePath', 'N/A')}
Work Area:           {task.get('WorkArea', 'N/A')}

DEPENDENCIES & HIERARCHY:
{'─'*50}
Parent Task:         {task.get('ParentTask', 'N/A')}
Dependent Tasks:     {task.get('DependentTasks', 'N/A')}
Dependency:          {task.get('Dependency', 'N/A')}
Level:               {task.get('Level', 'N/A')}

MONITORING & STATUS:
{'─'*50}
UUID:                {task.get('UUID', 'N/A')}
Is Logging:          {task.get('IsLogging', 'N/A')}
Jobs Log Hierarchy:  {task.get('JobsLogHierarchy', 'N/A')}
Exit Reason:         {task.get('ExitReason', 'N/A')}
Wait Reason:         {task.get('WaitReason', 'N/A')}
Jobs Wait Reason:    {task.get('JobsWaitReason', 'N/A')}
Suspend Reason:      {task.get('SuspendReason', 'N/A')}
"""
        text_widget.insert('1.0', technical_info)
        text_widget.config(state=tk.DISABLED)

    def _populate_custom_tab(self, parent, task):
        """Populate the Custom Attributes tab.""" 
        scrollbar = ttk.Scrollbar(parent)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget = tk.Text(parent, wrap=tk.WORD, yscrollcommand=scrollbar.set, font=('Courier', 9))
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=text_widget.yview)
        custom_info = f"""{'='*80}
CUSTOM ATTRIBUTES FOR TASK {task.get('TaskID', 'N/A')}
{'='*80}

"""
        # Get all CA_ attributes
        ca_attrs = [col for col in task.index if col.startswith('CA_')]
        if ca_attrs:
            custom_info += "CA_* ATTRIBUTES:\n"
            custom_info += "─" * 80 + "\n"
            for attr in sorted(ca_attrs):
                value = task.get(attr, 'N/A')
                custom_info += f"{attr:<35}: {value}\n"
        else:
            custom_info += "No CA_* custom attributes found.\n"
        # Also parse CustomAttributes field if it exists
        custom_attrs_raw = task.get('CustomAttributes', '')
        if custom_attrs_raw and custom_attrs_raw != 'N/A' and str(custom_attrs_raw).strip():
            custom_info += f"\n{'='*80}\n"
            custom_info += f"RAW CUSTOM ATTRIBUTES STRING:\n"
            custom_info += f"{'='*80}\n"
            custom_info += f"{custom_attrs_raw}\n\n"
            custom_info += f"PARSED CUSTOM ATTRIBUTES:\n"
            custom_info += f"{'─'*80}\n"
            # Parse key=value pairs
            try:
                pairs = custom_attrs_raw.split(',')
                for pair in pairs:
                    if '=' in pair:
                        key, value = pair.split('=', 1)
                        custom_info += f"{key.strip():<25}: {value.strip()}\n"
            except Exception as e:
                custom_info += f"Error parsing custom attributes: {e}\n"
        text_widget.insert('1.0', custom_info)
        text_widget.config(state=tk.DISABLED)

    def _populate_raw_tab(self, parent, task):
        """Populate the All XML Fields tab."""
        scrollbar = ttk.Scrollbar(parent)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text_widget = tk.Text(parent, wrap=tk.WORD, yscrollcommand=scrollbar.set, font=('Courier', 8))
        text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=text_widget.yview)
        raw_info = f"""{'='*100}
ALL XML FIELDS (RAW DATA) FOR TASK {task.get('TaskID', 'N/A')}
{'='*100}

Total Fields Available: {len(task.index)}

"""
        # Sort all fields and display them
        for field in sorted(task.index):
            value = task.get(field, 'N/A')
            # Truncate very long values for readability
            if isinstance(value, str) and len(str(value)) > 200:
                display_value = str(value)[:200] + "... [TRUNCATED]"
            else:
                display_value = str(value)
            raw_info += f"{field:<35}: {display_value}\n"
        text_widget.insert('1.0', raw_info)
        text_widget.config(state=tk.DISABLED)
    def open_ward(self, task):
        """Open ward for the task - Opens Xterm in CA_ward directory."""
        task_id = task.get('TaskID', 'N/A')
        wardarea = task.get('CA_ward', '')
        self.update_status(f"Opening ward for task {task_id}...", "info")
        if not wardarea:
            messagebox.showerror("Error", f"CA_ward not found for task {task_id}")
            logger.error(f"CA_ward not found for task {task_id}")
            return
        if not os.path.exists(wardarea):
            messagebox.showerror("Error", f"Ward area directory does not exist: {wardarea}")
            logger.error(f"Ward area directory does not exist: {wardarea}")
            return
        try:
            # Open xterm in the wardarea directory
            cmd = ['xterm', '-T', f'{wardarea}', '-e', f'cd "{wardarea}" && tcsh']
            subprocess.Popen(cmd)
            self.update_status(f"Opened ward terminal for task {task_id}", "success")
            logger.info(f"Successfully opened ward terminal for task {task_id} in {wardarea}")
        except Exception as e:
            error_msg = f"Failed to open ward terminal: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open ward terminal for task {task_id}: {str(e)}")
            self.update_status("Failed to open ward terminal", "error")
    def open_flow_log(self, task):
        """Open flow log file for the task - Opens CA_output_log_file in gvim."""
        task_id = task.get('TaskID', 'N/A')
        log_file = task.get('CA_output_log_file', '')
        self.update_status(f"Opening flow log for task {task_id}...", "info")
        if not log_file:
            messagebox.showerror("Error", f"CA_output_log_file not found for task {task_id}")
            logger.error(f"CA_output_log_file not found for task {task_id}")
            return
        if not os.path.exists(log_file):
            messagebox.showerror("Error", f"Log file does not exist: {log_file}")
            logger.error(f"Log file does not exist: {log_file}")
            return
        try:
            # Open the log file in gvim
            cmd = ['gvim', log_file]
            subprocess.Popen(cmd)
            self.update_status(f"Opened flow log for task {task_id}", "success")
            logger.info(f"Successfully opened flow log for task {task_id}: {log_file}")
        except Exception as e:
            error_msg = f"Failed to open flow log: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open flow log for task {task_id}: {str(e)}")
            self.update_status("Failed to open flow log", "error")

    def open_nbflow_gui(self, task):
        """Simple NBflow GUI: copy CA_ward/.gui_nbf, append setenv, execute."""
        task_id = task.get('TaskID', 'N/A')
        parent_task = task.get('ParentTask', task_id)
        ca_ward = task.get('CA_ward', '')
        self.update_status(f"Opening NBflow GUI for task {task_id}...", "info")
        if not ca_ward or not os.path.exists(ca_ward):
            messagebox.showerror("Error", f"CA_ward not found or invalid: {ca_ward}")
            return
        try:
            # Read existing __NB_FLOW_GUI_URL from .gui_nbf
            gui_nbf_source = os.path.join(ca_ward, ".gui_nbf")
            existing_url = None
            if os.path.exists(gui_nbf_source):
                with open(gui_nbf_source, 'r') as source:
                    for line in source:
                        # Extract existing setenv __NB_FLOW_GUI_URL value
                        if line.strip().startswith('setenv __NB_FLOW_GUI_URL'):
                            existing_url = line.strip().split(' ', 2)[-1] if len(line.strip().split(' ', 2)) > 2 else None
                            print(f"Found existing __NB_FLOW_GUI_URL: {existing_url}")
                            break
            # Create new URL by appending /{parent_task}
            if existing_url:
                new_url = f"{existing_url}/{parent_task}"
            else:
                # Fallback URL if no existing URL found
                new_url = f"https://nbflow-pesg.swiss.intel.com/feeder/scce02441316.zsc7.intel.com:45393/tasks/{parent_task}"
            print(f"New __NB_FLOW_GUI_URL: {new_url}")
            # Create tcsh script with new URL
            import tempfile
            with tempfile.NamedTemporaryFile(mode='w', suffix='.csh', delete=False) as temp_script:
                temp_script.write("#!/bin/tcsh -f\n\n")
                temp_script.write(f"setenv __NB_FLOW_GUI_URL {new_url}\n")
                temp_script.write("nbflow &\n")
                temp_script_path = temp_script.name
            # Make script executable and run it
            os.chmod(temp_script_path, 0o755)
            subprocess.run(temp_script_path, shell=True, executable="/bin/tcsh")

        except Exception as e:
            error_msg = f"Failed to launch NBflow GUI: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"NBflow GUI error for task {task_id}: {str(e)}")
            self.update_status("NBflow GUI failed", "error")
    def sort_column(self, col):
        """Sort table by column."""
        if self.filtered_df is None or self.filtered_df.empty:
            return
        if not hasattr(self, '_sort_order'):
            self._sort_order = {}
        ascending = self._sort_order.get(col, True)
        self._sort_order[col] = not ascending
        self.filtered_df = self.filtered_df.sort_values(by=col, ascending=ascending)
        self.populate_table()
    def clear_filters(self):
        """Clear all filters."""
        self.filters['block'].set('All Blocks')
        self.filters['config'].set('All Configs')
        self.filters['status'].set('All Status')
        self.filters['search'].set('')
        self.filters['jobs_only'].set(True)
        # Also stop auto-refresh when clearing filters
        self.refresh_interval.set('Off')
        self.stop_auto_refresh()
        self.apply_filters()
        self.update_status("Filters cleared and auto-refresh stopped", "info")
    def refresh_view(self):
        """Refresh the current view."""
        if self.current_file and self.current_file != "Live nbstatus":
            self.load_data_from_file(self.current_file)
        elif self.current_file == "Live nbstatus":
            self.load_live_data()
        else:
            self.update_status("No data loaded", "warning")
    def export_to_csv(self):
        """Export current view to CSV."""
        if self.filtered_df is None or self.filtered_df.empty:
            messagebox.showwarning("No Data", "No data to export")
            return
        filename = filedialog.asksaveasfilename(
            title="Export to CSV",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if filename:
            try:
                self.filtered_df.to_csv(filename, index=False)
                messagebox.showinfo("Success", f"Data exported to {filename}")
                self.update_status(f"Exported {len(self.filtered_df)} rows to CSV", "success")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to export:\n{str(e)}")
                logger.error(f"Export error: {e}", exc_info=True)
    def update_status(self, message: str, msg_type: str = "info"):
        """Update status bar message."""
        icons = {
            'info': '[INFO]',
            'success': '[OK]',
            'error': '[ERROR]',
            'warning': '[WARN]',
            'loading': '[WAIT]'
        }
        icon = icons.get(msg_type, '[INFO]')
        self.status_bar.config(text=f"{icon} {message}")
        self.root.update_idletasks()
    def open_report_dir(self, task):
        """Open report directory for the task."""
        task_id = task.get('TaskID', 'N/A')
        ca_ward = task.get('CA_ward', '')
        block = task.get('CA_block', '')
        tech = task.get('CA_tech', '')
        flow = task.get('CA_flow', '')
        self.update_status(f"Opening report dir for task {task_id}...", "info")
        if not ca_ward or not block or not tech or not flow:
            messagebox.showerror("Error", f"Missing required fields (CA_ward, CA_block, CA_tech, CA_flow) for task {task_id}")
            logger.error(f"Missing required fields for task {task_id}")
            return
        # Construct report directory path: CA_ward/runs/CA_block/CA_tech/CA_flow/reports
        ca_ward = ca_ward.rstrip('/.')
        report_dir = f"{ca_ward}/runs/{block}/{tech}/{flow}/reports"
        if not os.path.exists(report_dir):
            messagebox.showerror("Error", f"Report directory does not exist: {report_dir}")
            logger.error(f"Report directory does not exist: {report_dir}")
            return
        try:
            # Open xterm in the report directory
            cmd = ['xterm', '-T', f'Reports: {block}/{tech}/{flow}', '-e', f'cd "{report_dir}" && tcsh']
            subprocess.Popen(cmd)
            self.update_status(f"Opened report directory for task {task_id}", "success")
            logger.info(f"Successfully opened report directory for task {task_id}: {report_dir}")
        except Exception as e:
            error_msg = f"Failed to open report directory: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open report directory for task {task_id}: {str(e)}")
            self.update_status("Failed to open report directory", "error")
    def open_stage_csv(self, task):
        """Open stage CSV file for the task - reports/<stage>/<stage>.csv."""
        task_id = task.get('TaskID', 'N/A')
        ca_ward = task.get('CA_ward', '')
        block = task.get('CA_block', '')
        tech = task.get('CA_tech', '')
        flow = task.get('CA_flow', '')
        stage = task.get('CA_stagename', '')
        self.update_status(f"Opening stage CSV for task {task_id}...", "info")
        if not ca_ward or not block or not tech or not flow:
            messagebox.showerror("Error", f"Missing required fields (CA_ward, CA_block, CA_tech, CA_flow) for task {task_id}")
            logger.error(f"Missing required fields for task {task_id}")
            return
        if not stage:
            messagebox.showwarning("Warning", f"CA_stagename not found for task {task_id}. Cannot determine stage CSV path.")
            logger.warning(f"CA_stagename not found for task {task_id}")
            return
        # Construct stage CSV path: CA_ward/runs/CA_block/CA_tech/CA_flow/reports/<stage>/<stage>.csv
        ca_ward = ca_ward.rstrip('/.')
        csv_file = f"{ca_ward}/runs/{block}/{tech}/{flow}/reports/{stage}/{stage}.csv"
        if not os.path.exists(csv_file):
            messagebox.showwarning("Warning", f"Stage CSV file does not exist:\n{csv_file}")
            logger.warning(f"Stage CSV file does not exist: {csv_file}")
            return
        try:
            # Open the CSV file in built-in viewer
            self.show_csv_viewer(csv_file, f"Stage CSV: {stage}")
            self.update_status(f"Opened stage CSV for task {task_id}", "success")
            logger.info(f"Successfully opened stage CSV for task {task_id}: {csv_file}")
        except Exception as e:
            error_msg = f"Failed to open stage CSV: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open stage CSV for task {task_id}: {str(e)}")
            self.update_status("Failed to open stage CSV", "error")
    def open_log_viewer(self, task):
        """Open log viewer in xterm using icc2_log_viewer."""
        task_id = task.get('TaskID', 'N/A')
        log_file = task.get('CA_output_log_file', '')
        
        self.update_status(f"Opening log viewer for task {task_id}...", "info")
        
        if not log_file:
            messagebox.showerror("Error", f"CA_output_log_file not found for task {task_id}")
            logger.error(f"CA_output_log_file not found for task {task_id}")
            return
        
        if not os.path.exists(log_file):
            messagebox.showerror("Error", f"Log file does not exist: {log_file}")
            logger.error(f"Log file does not exist: {log_file}")
            return
        
        try:
            # Path to icc2_log_viewer
            log_viewer_cmd = '/nfs/site/disks/home_user/kushwaha/utility_scripts/sasi_scripts/scripts/icc2_log_viewer'
            
            if not os.path.exists(log_viewer_cmd):
                messagebox.showerror("Error", f"icc2_log_viewer not found at:\\n{log_viewer_cmd}")
                logger.error(f"icc2_log_viewer not found: {log_viewer_cmd}")
                return
            
            # Create temporary script file to run log viewer
            import tempfile
            with tempfile.NamedTemporaryFile(mode='w', suffix='.csh', delete=False) as temp_script:
                temp_script.write("#!/bin/tcsh -f\n\n")

                temp_script.write(f'{log_viewer_cmd} -v all --huge-file --no-merge "{log_file}"\n')
                temp_script.write('echo "Press Enter to close..."\n')
                temp_script.write("set dummy = $<\n")
                temp_script_path = temp_script.name
            
            # Make script executable
            os.chmod(temp_script_path, 0o755)
            
            # Run the script in xterm
            cmd = ['xterm', '-T', f'Log Viewer - Task {task_id}', '-e', temp_script_path]
            
            subprocess.Popen(cmd)
            
            self.update_status(f"Opened log viewer in xterm for task {task_id}", "success")
            logger.info(f"Successfully opened log viewer in xterm for task {task_id}: {log_file}")
            
        except Exception as e:
            error_msg = f"Failed to open log viewer: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open log viewer for task {task_id}: {str(e)}")
            self.update_status("Failed to open log viewer", "error")

    def view_qor_data(self, task):
        """View QOR Data report in browser using Python HTTP server."""
        task_id = task.get('TaskID', 'N/A')
        wardarea = task.get('CA_ward', '')
        block = task.get('CA_block', '')
        tech = task.get('CA_tech', '')
        flow = task.get('CA_flow', '')
        self.update_status(f"Opening QOR Data viewer for task {task_id}...", "info")
        
        if not wardarea:
            messagebox.showerror("Error", f"CA_ward not found for task {task_id}")
            logger.error(f"CA_ward not found for task {task_id}")
            return
        
        if not block:
            messagebox.showerror("Error", f"CA_block not found for task {task_id}")
            logger.error(f"CA_block not found for task {task_id}")
            return
        
        if not tech:
            messagebox.showerror("Error", f"CA_tech not found for task {task_id}")
            logger.error(f"CA_tech not found for task {task_id}")
            return
        
        # Build QOR report path: <ward>/runs/<block><tech>/<flow>/Qor_sum_reports/compare_qor_data
        qor_path = os.path.join(wardarea, "runs", block,tech, flow, "Qor_sum_reports", "compare_qor_data")
        
        logger.info(f"QOR path: {qor_path}")
        
        if not os.path.exists(qor_path):
            error_msg = f"QOR report directory not found:\n{qor_path}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"QOR report directory not found: {qor_path}")
            self.update_status("QOR report not found", "error")
            return
        
        # Check if index.html exists
        index_file = os.path.join(qor_path, "index.html")
        if not os.path.exists(index_file):
            error_msg = f"index.html not found in QOR report directory:\n{qor_path}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"index.html not found: {index_file}")
            return
        
        try:
            # Find an available port
            import socket
            def find_free_port():
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.bind(('', 0))
                    s.listen(1)
                    port = s.getsockname()[1]
                return port
            
            port = find_free_port()
            
            # Start HTTP server in a separate thread
            def start_server():
                os.chdir(qor_path)
                Handler = http.server.SimpleHTTPRequestHandler
                with socketserver.TCPServer(("", port), Handler) as httpd:
                    logger.info(f"Serving QOR report at http://localhost:{port}")
                    httpd.serve_forever()
            
            server_thread = threading.Thread(target=start_server, daemon=True)
            server_thread.start()
            
            # Give server a moment to start
            import time
            time.sleep(1)
            
            # Open browser
            url = f"http://localhost:{port}"
            webbrowser.open(url)
            
            self.update_status(f"QOR Data viewer opened at port {port}", "success")
            logger.info(f"Successfully opened QOR Data viewer for task {task_id} at {url}")
            
            # Info dialog removed - browser opens automatically
            
        except Exception as e:
            error_msg = f"Failed to open QOR Data viewer: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open QOR Data viewer for task {task_id}: {str(e)}")
            self.update_status("Failed to open QOR viewer", "error")


    def show_csv_viewer(self, csv_file: str, title: str = "CSV Viewer"):
        """Display CSV file in a built-in viewer window."""
        import csv
        # Create viewer window
        viewer = tk.Toplevel(self.root)
        viewer.title(title)
        viewer.geometry("1200x700")
        # Title label
        title_frame = ttk.Frame(viewer)
        title_frame.pack(fill=tk.X, padx=10, pady=5)
        ttk.Label(title_frame, text=f"File: {csv_file}", font=('Arial', 10, 'bold')).pack(anchor='w')
        # Search frame
        search_frame = ttk.Frame(viewer)
        search_frame.pack(fill=tk.X, padx=10, pady=5)
        ttk.Label(search_frame, text="Search:", font=('Arial', 10)).pack(side=tk.LEFT, padx=(0, 5))
        search_var = tk.StringVar()
        search_entry = ttk.Entry(search_frame, textvariable=search_var, width=40, font=('Arial', 10))
        search_entry.pack(side=tk.LEFT, padx=(0, 5))
        ttk.Label(search_frame, text="(case-insensitive, searches all columns)", 
                 font=('Arial', 9, 'italic')).pack(side=tk.LEFT)
        # Create frame for treeview with scrollbars
        tree_frame = ttk.Frame(viewer)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        # Scrollbars
        vsb = ttk.Scrollbar(tree_frame, orient="vertical")
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal")
        # Read CSV file
        try:
            with open(csv_file, 'r') as f:
                csv_reader = csv.reader(f)
                rows = list(csv_reader)
            if not rows:
                messagebox.showwarning("Empty File", "CSV file is empty")
                viewer.destroy()
                return
            # First row as headers
            headers = rows[0]
            data_rows = rows[1:]
            # Create Treeview
            tree = ttk.Treeview(tree_frame, columns=headers, show='headings',
                               yscrollcommand=vsb.set, xscrollcommand=hsb.set)
            vsb.config(command=tree.yview)
            hsb.config(command=tree.xview)
            # Configure columns
            for i, col in enumerate(headers):
                tree.heading(col, text=col, command=lambda c=col: self.sort_csv_column(tree, c, False))
                # Set column width based on content
                max_width = len(col) * 10
                for row in data_rows[:100]:  # Check first 100 rows for width
                    if i < len(row):
                        max_width = max(max_width, len(str(row[i])) * 8)
                tree.column(col, width=min(max_width, 300))
            # Store all data for filtering
            all_data = []
            for row in data_rows:
                # Pad row if it has fewer columns than headers
                padded_row = row + [''] * (len(headers) - len(row))
                all_data.append(padded_row[:len(headers)])
            
            # Create info label FIRST (before filter_data function)
            info_frame = ttk.Frame(viewer)
            info_frame.pack(fill=tk.X, padx=10, pady=5)
            info_label = ttk.Label(info_frame, text=f"Total Rows: {len(data_rows)} | Columns: {len(headers)}",
                     font=('Arial', 9))
            info_label.pack(side=tk.LEFT)
            
            # Function to filter and display data
            def filter_data(*args):
                # Clear existing items
                for item in tree.get_children():
                    tree.delete(item)
                search_term = search_var.get().lower().strip()
                displayed_count = 0
                for row in all_data:
                    # If no search term, show all rows
                    if not search_term:
                        tree.insert('', tk.END, values=row)
                        displayed_count += 1
                    else:
                        # Search in all columns (case-insensitive)
                        match_found = False
                        for cell in row:
                            if search_term in str(cell).lower():
                                match_found = True
                                break
                        if match_found:
                            tree.insert('', tk.END, values=row)
                            displayed_count += 1
                # Update info label
                if search_term:
                    info_label.config(text=f"Showing {displayed_count} of {len(all_data)} rows | Columns: {len(headers)} | Filter: '{search_var.get()}'")
                else:
                    info_label.config(text=f"Total Rows: {len(all_data)} | Columns: {len(headers)}")
            
            # Initial display
            filter_data()
            
            # Bind search to trigger filtering
            search_var.trace('w', filter_data)
            
            # Grid layout
            tree.grid(row=0, column=0, sticky='nsew')
            vsb.grid(row=0, column=1, sticky='ns')
            hsb.grid(row=1, column=0, sticky='ew')
            tree_frame.grid_rowconfigure(0, weight=1)
            tree_frame.grid_columnconfigure(0, weight=1)
            # Close button
            ttk.Button(viewer, text="Close", command=viewer.destroy).pack(pady=5)
            # Center window
            viewer.transient(self.root)
            viewer.update_idletasks()
            viewer.grab_set()
        except Exception as e:
            messagebox.showerror("Error", f"Failed to read CSV file:\n{str(e)}")
            logger.error(f"Failed to read CSV file {csv_file}: {e}")
            viewer.destroy()
    def sort_csv_column(self, tree, col, reverse):
        """Sort CSV viewer treeview by column."""
        data = [(tree.set(child, col), child) for child in tree.get_children('')]
        # Try numeric sort first, fall back to string sort
        try:
            data.sort(reverse=reverse, key=lambda x: float(x[0]) if x[0] else 0)
        except (ValueError, TypeError):
            data.sort(reverse=reverse, key=lambda x: str(x[0]).lower())
        for index, (_, child) in enumerate(data):
            tree.move(child, '', index)
        # Reverse sort next time
        tree.heading(col, command=lambda: self.sort_csv_column(tree, col, not reverse))
    def open_log(self, task):
        """Open log file in gvim after sourcing environment in xterm."""
        task_id = task.get('TaskID', 'N/A')
        stage = task.get('CA_stagename', '')
        taskname = task.get('Task', '')
        flow = task.get('CA_flow', '')
        wardarea = task.get('CA_ward', '')
        block = task.get('CA_block', '')
        
        # Determine log file path based on stage or taskname
        if stage and str(stage).strip() and str(stage).lower() != 'nan':
            # If stage exists, use: wardarea/NBFlogs/block/flow/stage.log
            log_file = f"{wardarea}/NBFlogs/{block}/{flow}/{stage}.log"
        else:
            # If no stage, use: wardarea/logs/taskname.log
            log_file = f"{wardarea}/logs/{taskname}.log"
        
        logger.info(f"Determined log file path: {log_file}")
        
        if not log_file:
            messagebox.showerror("Error", f"CA_output_log_file not found for task {task_id}")
            logger.error(f"CA_output_log_file not found for task {task_id}")
            return
            
        if not os.path.exists(log_file):
            messagebox.showerror("Error", f"Log file does not exist: {log_file}")
            logger.error(f"Log file does not exist: {log_file}")
            return
        
        try:
            # If we have ward area and block, source the environment
            if wardarea and block:
                wardarea = wardarea.rstrip('/.')
                setup_file = f"{wardarea}/setup/{block}_apr_fc_preFlowEnvDump.csh"
                
                if os.path.exists(setup_file):
                    # Create a temp script that sources env and opens gvim
                    import tempfile
                    with tempfile.NamedTemporaryFile(mode='w', suffix='.csh', delete=False) as temp_script:
                        temp_script.write("#!/bin/tcsh -f\n\n")
                        temp_script.write(f"source {setup_file}\n")
                        temp_script.write(f"gvim {log_file} &\n")
                        temp_script.write("exit\n")
                        temp_script_path = temp_script.name
                    
                    os.chmod(temp_script_path, 0o755)
                    
                    # Open xterm to run the script
                    cmd = ['xterm', '-T', f'Log Viewer - {task_id}', '-e', temp_script_path]
                    subprocess.Popen(cmd)
                    
                    self.update_status(f"Opened log with environment for task {task_id}", "success")
                    logger.info(f"Successfully opened log with environment for task {task_id}: {log_file}")
                    return
            
            # Fallback: Open directly in gvim without sourcing
            cmd = ['gvim', log_file]
            subprocess.Popen(cmd)
            self.update_status(f"Opened log for task {task_id}", "success")
            logger.info(f"Successfully opened log for task {task_id}: {log_file}")
            
        except Exception as e:
            error_msg = f"Failed to open log: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open log for task {task_id}: {str(e)}")
            self.update_status("Failed to open log", "error")

    def open_ndm(self, task):
        """Open NDM - xterm in ward area with sourced environment."""
        task_id = task.get('TaskID', 'N/A')
        wardarea = task.get('CA_ward', '')
        block = task.get('CA_block', '')
        tech = task.get('CA_tech', '')
        flow = task.get('CA_flow', '')
        nb_pool = task.get('CA_nb_pool', '')
        nb_qslot = task.get('CA_nb_qslot', '')
        nb_class = task.get('CA_nb_class', '')
        logger.info(f"=== Opening NDM for task {task_id} ===")
        self.update_status(f"Opening NDM for task {task_id}...", "info")
        # Log all task attributes
        logger.info(f"Task attributes:")
        logger.info(f"  CA_ward: {wardarea}")
        logger.info(f"  CA_block: {block}")
        logger.info(f"  CA_tech: {tech}")
        logger.info(f"  CA_flow: {flow}")
        logger.info(f"  CA_nb_pool: {nb_pool}")
        logger.info(f"  CA_nb_qslot: {nb_qslot}")
        logger.info(f"  CA_nb_class: {nb_class}")
        logger.info(f"  CA_stagename: {task.get('CA_stagename', '')}")
        logger.info(f"  CA_design: {task.get('CA_design', '')}")
        if not wardarea:
            messagebox.showerror("Error", f"CA_ward not found for task {task_id}")
            logger.error(f"CA_ward not found for task {task_id}")
            return
        if not block:
            messagebox.showerror("Error", f"CA_block not found for task {task_id}")
            logger.error(f"CA_block not found for task {task_id}")
            return
        if not os.path.exists(wardarea):
            messagebox.showerror("Error", f"Ward area directory does not exist: {wardarea}")
            logger.error(f"Ward area directory does not exist: {wardarea}")
            return
        # Construct the setup file path
        wardarea = wardarea.rstrip('/.')
        setup_file = f"{wardarea}/setup/{block}_apr_fc_preFlowEnvDump.csh"
        logger.info(f"Setup file path: {setup_file}")
        if not os.path.exists(setup_file):
            logger.warning(f"Setup file does not exist: {setup_file}")
            messagebox.showwarning("Warning", f"Setup file does not exist:\n{setup_file}\n\nOpening terminal anyway...")
            # Continue anyway to open terminal
        try:
            # Construct the nbjob command
            # Get stage name and design for NDM path
            stage = task.get('CA_stagename', '')
            design = task.get('CA_design', block)  # Use design if available, fallback to block
            logger.info(f"Extracted values:")
            logger.info(f"  stage: {stage}")
            logger.info(f"  design: {design}")
            # Construct the nbjob command with proper NDM path: outputs/<stage>/<design>.ndm
            ndm_path = f"{wardarea}/runs/{block}/{tech}/{flow}/outputs/{stage}/{design}.ndm"
            logger.info(f"NDM path: {ndm_path}")
            nbjob_cmd = f'nbjob run --target {nb_pool} --qslot {nb_qslot} --class "{nb_class}" Ifc_shell -B {block} -D {block} -F apr_fc -P -I -S {ndm_path}'
            logger.info(f"nbjob command: {nbjob_cmd}")
            # Create tcsh command that sources the setup file and echoes the nbjob command
            if os.path.exists(setup_file):
                tcsh_cmd = f'cd {wardarea} && source {setup_file} && echo " Running NDM Command:" && echo {nbjob_cmd} && echo "" && sleep 10 && {nbjob_cmd} && exit '
            else:
                tcsh_cmd = f'cd "{wardarea}" && echo "NDM Command:" && echo "{nbjob_cmd}" && echo "Setup not found " && exit'
            logger.info(f"tcsh command: {tcsh_cmd}")
            # Open xterm with the sourced environment
            cmd = ['xterm', '-T', f'NDM: {block}', '-e', tcsh_cmd]
            logger.info(f"xterm command array: {cmd}")
            # Execute and capture process info
            process = subprocess.Popen(cmd)
            logger.info(f"subprocess.Popen executed successfully, PID: {process.pid}")
            self.update_status(f"Opened NDM terminal for task {task_id}", "success")
            logger.info(f"Successfully opened NDM terminal for task {task_id} in {wardarea}")
            logger.info(f"=== NDM open completed ===")
        except Exception as e:
            error_msg = f"Failed to open NDM terminal: {str(e)}"
            messagebox.showerror("Error", error_msg)
            logger.error(f"Failed to open NDM terminal for task {task_id}: {str(e)}")
            logger.exception("Full exception traceback:")
            self.update_status("Failed to open NDM terminal", "error")

    def on_refresh_interval_changed(self, event=None):
        """Handle refresh interval change."""
        interval = self.refresh_interval.get()
        # Stop any existing auto-refresh
        self.stop_auto_refresh()
        if interval == 'Off':
            self.update_status("Auto-refresh disabled", "info")
            return
        # Parse interval and convert to milliseconds
        interval_ms = self.parse_interval(interval)
        if interval_ms:
            self.start_auto_refresh(interval_ms)
            self.update_status(f"Auto-refresh enabled: every {interval}", "info")
            logger.info(f"Auto-refresh started with interval: {interval} ({interval_ms}ms)")
    def parse_interval(self, interval_str):
        """Parse interval string to milliseconds."""
        if interval_str == 'Off':
            return None
        # Map interval strings to milliseconds
        intervals = {
            '10s': 10 * 1000,
            '30s': 30 * 1000,
            '1m': 60 * 1000,
            '5m': 5 * 60 * 1000,
            '10m': 10 * 60 * 1000,
            '30m': 30 * 60 * 1000
        }
        return intervals.get(interval_str, None)
    def start_auto_refresh(self, interval_ms):
        """Start auto-refresh with given interval in milliseconds."""
        self.auto_refresh_job = self.root.after(interval_ms, self.auto_refresh_callback)
        logger.info(f"Scheduled auto-refresh job: {self.auto_refresh_job}")
    def stop_auto_refresh(self):
        """Stop auto-refresh."""
        if self.auto_refresh_job:
            self.root.after_cancel(self.auto_refresh_job)
            logger.info(f"Cancelled auto-refresh job: {self.auto_refresh_job}")
            self.auto_refresh_job = None
    def auto_refresh_callback(self):
        """Callback for auto-refresh."""
        logger.info("Auto-refresh triggered")
        self.refresh_view()
        # Schedule next refresh if still enabled
        interval = self.refresh_interval.get()
        if interval != 'Off':
            interval_ms = self.parse_interval(interval)
            if interval_ms:
                self.auto_refresh_job = self.root.after(interval_ms, self.auto_refresh_callback)
    def show_about(self):
        """Show about dialog."""
        about_text = """
Netbatch Status Viewer
Version 1.0

Author: Shyam Sunder Kushwaha
Email: shyam.sunder.kushwaha@intel.com
Date: November 2, 2025

Features:
• Load XML files or live nbstatus data
• Filter by Block, Config, Status
• Search across multiple fields
• View detailed task information
• Analytics dashboard
• Export to CSV

© 2025 Intel Corporation
        """
        messagebox.showinfo("About", about_text)


def main():
    """Main entry point."""
    import argparse
    parser = argparse.ArgumentParser(description='Netbatch Status Viewer GUI')
    parser.add_argument('--xml-file', type=str, help='XML file to load on startup')
    args = parser.parse_args()
    root = tk.Tk()
    app = NetbatchViewerGUI(root)

    # Auto-load live data on startup

    # Auto-load live data on startup
    app.load_live_data()
    if args.xml_file:
        app.load_data_from_file(args.xml_file)
    root.mainloop()


if __name__ == '__main__':
    main()
