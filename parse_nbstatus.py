#!/usr/intel/pkgs/python3/3.13.2/bin/python3
"""
Netbatch Status XML Parser
===========================

This script parses Netbatch status XML files and converts them into a pandas DataFrame.
Each task entry is represented with TaskID as the key and all other attributes as columns.

Author: Shyam Sunder Kushwaha
Email: shyam.sunder.kushwaha@intel.com
Date: November 2, 2025
Version: 1.1

Usage:
    # Parse from existing XML file
    python parse_nbstatus.py <xml_file_path>
    
    # Generate and parse live nbstatus output
    python parse_nbstatus.py --live
    
    # Generate live nbstatus and keep temp file for debugging
    python parse_nbstatus.py --live --keep-temp
    
    As a module:
    from parse_nbstatus import parse_nbstatus_xml, parse_nbstatus_live
    
    # From file
    df = parse_nbstatus_xml('path/to/file.xml')
    
    # From live nbstatus command
    df = parse_nbstatus_live()
"""

import UsrIntel.R1

import sys
import os
import logging
import xml.etree.ElementTree as ET
import pandas as pd
from typing import Dict, List, Optional, Any
import argparse
from datetime import datetime


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('nbstatus_parser.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class NetbatchXMLParser:
    """
    Parser class for Netbatch status XML files.
    
    This class handles parsing of XML files containing Netbatch task information
    and converts them into structured pandas DataFrames.
    """
    
    def __init__(self, xml_file_path: str):
        """
        Initialize the parser with an XML file path.
        
        Args:
            xml_file_path (str): Path to the XML file to parse
            
        Raises:
            FileNotFoundError: If the XML file doesn't exist
            ValueError: If the file path is empty or None
        """
        if not xml_file_path:
            raise ValueError("XML file path cannot be empty or None")
        
        if not os.path.exists(xml_file_path):
            raise FileNotFoundError(f"XML file not found: {xml_file_path}")
        
        self.xml_file_path = xml_file_path
        self.tree = None
        self.root = None
        logger.info(f"Initialized parser for file: {xml_file_path}")
    
    def load_xml(self) -> None:
        """
        Load and parse the XML file.
        
        Raises:
            ET.ParseError: If the XML file is malformed
            Exception: For any other unexpected errors during parsing
        """
        try:
            logger.info(f"Loading XML file: {self.xml_file_path}")
            self.tree = ET.parse(self.xml_file_path)
            self.root = self.tree.getroot()
            logger.info("XML file loaded successfully")
        except ET.ParseError as e:
            logger.error(f"Failed to parse XML file: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error while loading XML: {e}")
            raise
    
    def parse_custom_attributes(self, custom_attr_text: str) -> Dict[str, str]:
        """
        Parse the CustomAttributes field.
        
        CustomAttributes contain comma-separated key=value pairs.
        The '__@@__' separator in values is replaced with spaces.
        
        Args:
            custom_attr_text (str): Raw CustomAttributes text
            
        Returns:
            Dict[str, str]: Dictionary with 'CA_' prefixed keys and parsed values
            
        Example:
            Input: "nb_class=SLES15&&128G&&4C,debugcommand=__@@__Ifc_shell__@@__-B"
            Output: {"CA_nb_class": "SLES15&&128G&&4C", "CA_debugcommand": "Ifc_shell -B"}
        """
        custom_attrs = {}
        
        if not custom_attr_text:
            logger.debug("CustomAttributes field is empty")
            return custom_attrs
        
        try:
            # Split by comma to get individual key=value pairs
            pairs = custom_attr_text.split(',')
            
            for pair in pairs:
                if '=' in pair:
                    key, value = pair.split('=', 1)
                    # Replace __@@__ with space and clean up
                    cleaned_value = value.replace('__@@__', ' ')
                    # Add CA_ prefix to the key
                    custom_attrs[f'CA_{key.strip()}'] = cleaned_value.strip()
                    logger.debug(f"Parsed custom attribute: CA_{key.strip()} = {cleaned_value.strip()}")
            
            # Add extra attributes if flow=apr_fc and Ifc_shell is present
            if custom_attrs.get('CA_flow') == 'apr_fc' and 'CA_jobcommand' in custom_attrs:
                jobcommand = custom_attrs['CA_jobcommand']
                
                if 'Ifc_shell' in jobcommand:
                    logger.debug("Found flow=apr_fc with Ifc_shell, adding extra attributes")
                    
                    # 1. CA_design: Extract string after -D
                    import re
                    #design_match = re.search(r'-D\s+(\S+)', jobcommand)
                    #if design_match:
                        #custom_attrs['CA_design'] = design_match.group(1)
                        #ogger.debug(f"Added CA_design: {custom_attrs['CA_design']}")
                    
                    # 2. CA_output_log_file: Construct path CA_ward/runs/CA_block/CA_tech/CA_flow/<output_log_file>
                    output_log_match = re.search(r'-output_log_file\s+(\S+)', jobcommand)
                    if output_log_match:
                        log_file = output_log_match.group(1)
                        ward = custom_attrs.get('CA_ward', '')
                        block = custom_attrs.get('CA_block', '')
                        tech = custom_attrs.get('CA_tech', '')
                        flow = custom_attrs.get('CA_flow', '')
                        design = custom_attrs.get('CA_design', '')
                        
                        if ward and block and tech and flow:
                            # Remove trailing /. from ward if present
                            ward = ward.rstrip('/.')
                            custom_attrs['CA_output_log_file'] = f"{ward}/runs/{block}/{tech}/{flow}/{log_file}"
                            logger.debug(f"Added CA_output_log_file: {custom_attrs['CA_output_log_file']}")
                    
                    # 3. CA_reviewcommand: Remove -f <filename> from jobcommand
                    reviewcommand = re.sub(r'-f\s+\S+', '', jobcommand)
                    custom_attrs['CA_reviewcommand'] = reviewcommand.strip()
                    logger.debug(f"Added CA_reviewcommand: {custom_attrs['CA_reviewcommand']}")
        
        except Exception as e:
            logger.warning(f"Error parsing CustomAttributes: {e}. Text: {custom_attr_text}")
        
        return custom_attrs
    
    def parse_entry(self, entry: ET.Element) -> Optional[Dict[str, Any]]:
        """
        Parse a single entry element from the XML.
        
        Args:
            entry (ET.Element): XML entry element to parse
            
        Returns:
            Optional[Dict[str, Any]]: Dictionary containing all entry attributes,
                                      or None if TaskID is missing
        """
        try:
            task_data = {}
            
            # Extract all child elements
            for child in entry:
                tag = child.tag
                text = child.text if child.text else ''
                
                # Special handling for CustomAttributes
                if tag == 'CustomAttributes':
                    custom_attrs = self.parse_custom_attributes(text)
                    task_data.update(custom_attrs)
                else:
                    task_data[tag] = text.strip() if text else ''
            
            # Validate that TaskID exists
            if 'TaskID' not in task_data:
                logger.warning("Entry found without TaskID, skipping")
                return None
            
            logger.debug(f"Successfully parsed entry for TaskID: {task_data.get('TaskID')}")
            return task_data
        
        except Exception as e:
            logger.error(f"Error parsing entry: {e}")
            return None
    
    def parse_to_dataframe(self) -> pd.DataFrame:
        """
        Parse the entire XML file and convert to a pandas DataFrame.
        
        Returns:
            pd.DataFrame: DataFrame with TaskID as index and all attributes as columns
            
        Raises:
            ValueError: If no valid entries are found in the XML
            Exception: For any unexpected errors during parsing
        """
        if self.root is None:
            logger.info("XML not loaded, loading now...")
            self.load_xml()
        
        try:
            all_tasks = []
            
            # Find all entry elements
            entries = self.root.findall('.//entry')
            logger.info(f"Found {len(entries)} entries in XML file")
            
            if not entries:
                raise ValueError("No entry elements found in XML file")
            
            # Parse each entry
            for idx, entry in enumerate(entries, 1):
                task_data = self.parse_entry(entry)
                if task_data:
                    all_tasks.append(task_data)
                    logger.debug(f"Processed entry {idx}/{len(entries)}")
            
            if not all_tasks:
                raise ValueError("No valid task entries found in XML file")
            
            # Create DataFrame
            logger.info(f"Creating DataFrame with {len(all_tasks)} tasks")
            df = pd.DataFrame(all_tasks)
            
            # Set TaskID as index if it exists
            if 'TaskID' in df.columns:
                df.set_index('TaskID', inplace=True)
                logger.info("Set TaskID as DataFrame index")
            
            logger.info(f"DataFrame created successfully with shape: {df.shape}")
            return df
        
        except ValueError as e:
            logger.error(f"Validation error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error while creating DataFrame: {e}")
            raise


def generate_nbstatus_xml(temp_file: Optional[str] = None) -> str:
    """
    Generate XML file by running nbstatus command.
    
    Executes: nbstatus tasks --field all --format xml
    
    Args:
        temp_file (Optional[str]): Path to temporary file. If None, generates a unique temp file.
        
    Returns:
        str: Path to the generated XML file
        
    Raises:
        RuntimeError: If the nbstatus command fails
        Exception: For any other unexpected errors
        
    Example:
        >>> xml_file = generate_nbstatus_xml()
        >>> df = parse_nbstatus_xml(xml_file)
    """
    import subprocess
    import tempfile
    
    try:
        # Generate temp file path if not provided
        if temp_file is None:
            temp_fd, temp_file = tempfile.mkstemp(suffix='.xml', prefix='nbstatus_')
            os.close(temp_fd)  # Close the file descriptor
            logger.info(f"Generated temporary file: {temp_file}")
        
        logger.info("Executing: nbstatus tasks --field all --format xml")
        
        # Execute the nbstatus command
        cmd = "nbstatus tasks --field all --format xml"
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            executable='/bin/tcsh'
        )
        
        if result.returncode != 0:
            error_msg = f"nbstatus command failed with return code {result.returncode}"
            if result.stderr:
                error_msg += f"\nError: {result.stderr}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)
        
        # Write output to temp file
        with open(temp_file, 'w') as f:
            f.write(result.stdout)
        
        logger.info(f"XML output written to: {temp_file}")
        return temp_file
    
    except Exception as e:
        logger.error(f"Failed to generate XML from nbstatus: {e}")
        # Clean up temp file if it was created
        if temp_file and os.path.exists(temp_file):
            try:
                os.remove(temp_file)
                logger.info(f"Cleaned up temporary file: {temp_file}")
            except Exception as cleanup_error:
                logger.warning(f"Failed to clean up temp file: {cleanup_error}")
        raise


def parse_nbstatus_xml(xml_file_path: str, output_csv: Optional[str] = None) -> pd.DataFrame:
    """
    Main function to parse Netbatch status XML file.
    
    This function can be used as a standalone API or called from other scripts.
    
    Args:
        xml_file_path (str): Path to the XML file to parse
        output_csv (Optional[str]): If provided, save DataFrame to this CSV file
        
    Returns:
        pd.DataFrame: Parsed data as a DataFrame
        
    Raises:
        FileNotFoundError: If the XML file doesn't exist
        ValueError: If the XML file is invalid or empty
        Exception: For any other unexpected errors
        
    Example:
        >>> df = parse_nbstatus_xml('nbstatus_task.xml')
        >>> print(df.head())
        >>> df = parse_nbstatus_xml('nbstatus_task.xml', output_csv='output.csv')
    """
    try:
        logger.info(f"Starting parsing process for: {xml_file_path}")
        
        # Create parser instance
        parser = NetbatchXMLParser(xml_file_path)
        
        # Parse to DataFrame
        df = parser.parse_to_dataframe()
        
        # Optionally save to CSV
        if output_csv:
            logger.info(f"Saving DataFrame to CSV: {output_csv}")
            df.to_csv(output_csv, index=True)
            logger.info(f"DataFrame saved successfully to: {output_csv}")
        
        return df
    
    except Exception as e:
        logger.error(f"Failed to parse XML file: {e}")
        raise


def parse_nbstatus_live(output_csv: Optional[str] = None, keep_temp: bool = False) -> pd.DataFrame:
    """
    Generate XML from nbstatus command and parse it directly.
    
    This is a convenience function that combines generate_nbstatus_xml and parse_nbstatus_xml.
    The temporary XML file is deleted after parsing unless keep_temp=True.
    
    Args:
        output_csv (Optional[str]): If provided, save DataFrame to this CSV file
        keep_temp (bool): If True, keep the temporary XML file instead of deleting it
        
    Returns:
        pd.DataFrame: Parsed data as a DataFrame
        
    Raises:
        RuntimeError: If the nbstatus command fails
        Exception: For any other unexpected errors
        
    Example:
        >>> df = parse_nbstatus_live()
        >>> df = parse_nbstatus_live(output_csv='results.csv', keep_temp=True)
    """
    temp_file = None
    try:
        logger.info("Generating XML from live nbstatus command")
        
        # Generate XML from nbstatus command
        temp_file = generate_nbstatus_xml()
        
        # Parse the generated XML
        df = parse_nbstatus_xml(temp_file, output_csv)
        
        logger.info("Successfully parsed live nbstatus data")
        return df
    
    finally:
        # Clean up temp file unless keep_temp is True
        if temp_file and os.path.exists(temp_file) and not keep_temp:
            try:
                os.remove(temp_file)
                logger.info(f"Deleted temporary file: {temp_file}")
            except Exception as e:
                logger.warning(f"Failed to delete temporary file {temp_file}: {e}")
        elif temp_file and keep_temp:
            logger.info(f"Keeping temporary file as requested: {temp_file}")


def main():
    """
    Main entry point for command-line usage.
    
    Parses command-line arguments and executes the XML parsing.
    """
    parser = argparse.ArgumentParser(
        description='Parse Netbatch status XML files and convert to DataFrame',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Parse XML and display summary
  python parse_nbstatus.py nbstatus_task.xml
  
  # Parse XML and save to CSV
  python parse_nbstatus.py nbstatus_task.xml --output results.csv
  
  # Generate XML from live nbstatus
  python parse_nbstatus.py --live
  
  # Enable debug logging
  python parse_nbstatus.py nbstatus_task.xml --debug
        """
    )
    
    parser.add_argument(
        'xml_file',
        type=str,
        nargs='?',
        default=None,
        help='Path to the Netbatch status XML file (optional if using --live)'
    )
    
    parser.add_argument(
        '-o', '--output',
        type=str,
        default=None,
        help='Output CSV file path (optional)'
    )
    
    parser.add_argument(
        '-d', '--debug',
        action='store_true',
        help='Enable debug logging'
    )
    
    parser.add_argument(
        '--show-sample',
        action='store_true',
        help='Display first 5 rows of the DataFrame'
    )
    
    parser.add_argument(
        '--live',
        action='store_true',
        help='Generate XML from live nbstatus command instead of reading a file'
    )
    
    parser.add_argument(
        '--keep-temp',
        action='store_true',
        help='Keep temporary XML file when using --live (for debugging)'
    )
    
    args = parser.parse_args()
    
    # Validate arguments
    if not args.live and not args.xml_file:
        parser.error("xml_file is required unless --live is specified")
    
    if args.live and args.xml_file:
        parser.error("Cannot specify both xml_file and --live")
    
    # Set debug level if requested
    if args.debug:
        logger.setLevel(logging.DEBUG)
        logger.info("Debug logging enabled")
    
    try:
        # Parse the XML file (either from file or live nbstatus)
        if args.live:
            print("\n" + "="*80)
            print("Generating XML from live nbstatus command...")
            print("="*80 + "\n")
            df = parse_nbstatus_live(output_csv=args.output, keep_temp=args.keep_temp)
            source_file = "Live nbstatus command"
        else:
            df = parse_nbstatus_xml(args.xml_file, args.output)
            source_file = args.xml_file
        
        # Print summary
        print("\n" + "="*80)
        print("NETBATCH STATUS XML PARSER - SUMMARY")
        print("="*80)
        print(f"Source: {source_file}")
        print(f"Total Tasks: {len(df)}")
        print(f"Total Columns: {len(df.columns)}")
        print(f"Column Names: {', '.join(df.columns.tolist()[:10])}{'...' if len(df.columns) > 10 else ''}")
        print("="*80)
        
        # Show sample if requested
        if args.show_sample:
            print("\nFirst 5 rows:")
            print(df.head())
        
        # Show custom attributes
        ca_columns = [col for col in df.columns if col.startswith('CA_')]
        if ca_columns:
            print(f"\nCustom Attributes Found ({len(ca_columns)}):")
            for col in ca_columns:
                print(f"  - {col}")
        
        print("\n✓ Parsing completed successfully!")
        
        if args.output:
            print(f"✓ Results saved to: {args.output}")
        
        return 0
    
    except FileNotFoundError as e:
        logger.error(f"File not found: {e}")
        print(f"\n✗ Error: {e}", file=sys.stderr)
        return 1
    
    except ValueError as e:
        logger.error(f"Invalid data: {e}")
        print(f"\n✗ Error: {e}", file=sys.stderr)
        return 1
    
    except Exception as e:
        logger.error(f"Unexpected error: {e}", exc_info=True)
        print(f"\n✗ Unexpected error: {e}", file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
