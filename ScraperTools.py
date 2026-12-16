from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from dotenv import load_dotenv
import os
import pandas as pd
import csv
import re
from xpath_map import xpath_map


load_dotenv()

class ScraperTools():

    def __init__(self):

        self.service = Service(ChromeDriverManager().install())
        self.driver = webdriver.Chrome(service=self.service)
        self.actions = ActionChains(self.driver)
        self.missing_fields = {}
        self.output_dict = {}
        self.reel_id_map = {}
        self.inaccessible_span_lengths = {}


   # Startup functions
    #---------------------------------------------------------------------------------------------------------------
    def get_url(self):

        self.driver.get(
            "https://office.ikegps.com/#/login")


    def login(self, username, password):

        self.login = WebDriverWait(self.driver, 10).until(EC.presence_of_element_located(
            (By.CLASS_NAME, "mdl-button--raised")))



        login_button = self.driver.find_element(
            By.CLASS_NAME, "mdl-button--raised")



        login_button.click()


        username_input = self.driver.find_element(
            By.CLASS_NAME, "input")

        username_input.send_keys(username + Keys.ENTER)

        WebDriverWait(self.driver, 10).until(
            EC.presence_of_element_located(
            (By.NAME, "password")
            )
        )


        password_input = self.driver.find_element(
            By.NAME, "password")

        password_input.send_keys(password + Keys.ENTER)


    def get_project(self, job_name):

        self.get_project = WebDriverWait(self.driver, 10).until(EC.presence_of_element_located(
            (By.XPATH, "//span[@title='" + job_name + "']")))

        project = self.driver.find_element(
            By.XPATH, "//span[@title='" + job_name + "']")

        project.click()
        self.actions.send_keys(Keys.TAB * 2)
        self.actions.send_keys(Keys.ENTER)
        self.actions.perform()


    def get_pole_id_list(self):

        self.get_pole_list = WebDriverWait(self.driver, 10).until(EC.presence_of_element_located(
            (By.CLASS_NAME, "c-CollectionCard__link")))

        poles = self.driver.find_elements(
            By.CLASS_NAME, "c-CollectionCard__link")

        pole_ids = [pole.get_attribute("title") for pole in poles]

        pole_ids.sort(key=lambda x: x[0])

        return pole_ids


    def get_next_pole(self, pole_id):

        next_pole = self.driver.find_element(
            By.XPATH, "//span[@title='" + pole_id + "']")

        next_pole.click()


# Data extraction functions
#--------------------------------------------------------------------------------------------------------------- 
    def extract_data(self, element, data_type, extracted_data=None):

        extractors = {
            "value": lambda el: el.get_attribute("value"),
            "text": lambda el: el.text,
            "slider": lambda el: el.is_selected(),
        }

        if data_type:
            extracted_data =  extractors[data_type](element)

        if not extracted_data:
            for extractor in extractors.values():
                try:
                    extracted_data = extractor(element)
                    if extracted_data:
                        return extracted_data
                except Exception:
                    continue

        return extracted_data


        
    def get_field_data(self, pole_id, field, field_xpath, data_type, form_name, fallback_xpath=None, fallback_data_type=None):

        try:
            field_element = self.driver.find_element(By.XPATH, field_xpath)
            print(f"{pole_id}: Found field: {field} \n")

            field_data = self.extract_data(field_element, data_type)

            if not field_data:
                self.missing_fields.setdefault(pole_id, []).append(f"{form_name} {field}")
            return field_data

        except NoSuchElementException:
            if fallback_xpath:
                try:
                    fallback_element = self.driver.find_element(By.XPATH, fallback_xpath)
                    fallback_data = self.extract_data(fallback_element, fallback_data_type)

                    if fallback_data:
                        print(f"{pole_id}: Found field via fallback: {field} \n")

                        if data_type == fallback_data_type:
                            parsed_data = self.parse_composite_span_summary(field_data)

                            if field == "span_length_ft":
                                return parsed_data["feet"]
                            
                            elif field == "span_length_in":
                                return parsed_data["inches"]
                except NoSuchElementException:
                    pass

        print(f"{pole_id}: No field found: {field} \n")
        self.missing_fields.setdefault(pole_id, []).append(f"{form_name} {field}")
        return None



    def get_subform_field_data(self, pole_id, field, field_xpath, data_type, form_name, fallback_xpath=None, fallback_data_type=None):


        if field in ("span_length_ft", "span_length_in"):
            print(f"DEBUG entering get_subform_field_data: field={field} data_type={data_type} fallback_xpath={fallback_xpath!r}")



        field_elements = self.driver.find_elements(By.XPATH, field_xpath)
        used_fallback = False

        if not field_elements and fallback_xpath:
            field_elements = self.driver.find_elements(By.XPATH, fallback_xpath)
            data_type = fallback_data_type
            used_fallback = True
            if field_elements:
                print(f"{pole_id}: Found data for field {field} via fallback")

        field_data = []

        for i, element in enumerate(field_elements):
            try:
                data = self.extract_data(element, data_type)

                if used_fallback and data:
                    parsed_data = self.parse_composite_span_summary(data)
                    if parsed_data:
                        if field == "span_length_ft":
                            data = parsed_data["feet"]
                        elif field == "span_length_in":
                            data = parsed_data["inches"]

                print(f"{pole_id}: Found data for field {field} (element {i+1}) \n")

                field_data.append(data)

                if not data:
                    self.missing_fields.setdefault(pole_id, []).append(f"{form_name} {field}")

            except Exception as e:
                print(f"{pole_id}: No data found for field {field} (element {i+1}): {str(e)} \n")
                self.missing_fields.setdefault(pole_id, []).append(f"{form_name} {field}")
                field_data.append(None)


        if field in ("span_length_ft", "span_length_in"):
            print(f"DEBUG returning: field={field} field_data={field_data}")


        return field_data

    def parse_composite_span_summary(self, text):
        match = re.match(r"(\d+)'(?:\s*(\d+)\")?", text.strip())
        if not match:
            return None

        feet, inches = match.groups()
        return {
            "feet": float(feet),
            "inches": float(inches) if inches else 0.0,
        }

    def process_data(self, pole_id, form_name, section, working_dict):
            
        field_data = {}

        for field, field_info in section["fields"].items():
            form_count_field = f"{form_name}_count"
            if field == form_count_field: 
                continue
            field_xpath = field_info["xpath"]
            field_data_type = field_info["data type"]
            field_fallback_xpath = field_info.get("fallback_xpath")
            field_fallback_data_type = field_info.get("fallback_data_type")


            if field in ("span_length_ft", "span_length_in"):
                print(f"DEBUG [{field}] primary_xpath={field_xpath!r} fallback_xpath={field_fallback_xpath!r} fallback_data_type={field_fallback_data_type!r} \n")


            field_data[field] = self.get_subform_field_data(
                pole_id, field, field_xpath, field_data_type, form_name, field_fallback_xpath, field_fallback_data_type
            )

        if form_name == "main":
            form_instance_count = 1
        else:
            try: # If in a subform
                form_count_info = section["fields"][form_count_field]
            except KeyError: # If in a parent form
                form_count_info = None

            print(form_count_info)

            if form_count_info:
                form_instance_count = self.get_field_data(
                    pole_id, form_count_field, form_count_info["xpath"], form_count_info["data type"]
                )
                form_instance_count = int(form_instance_count) if form_instance_count else 0
            else:
                form_instance_count = 0

            
            form_instance_count = int(form_instance_count) if form_instance_count else 0

        print(f"{pole_id}: form_name={form_name} form_instance_count={form_instance_count}")

        for i in range(form_instance_count):
            instance_key = f"{form_name}{i + 1}"
            working_dict.setdefault(instance_key, {})

            for field, values in field_data.items():
                if i < len(values):
                    working_dict[instance_key][field] = values[i]
                else:
                    working_dict[instance_key][field] = None
                    print(f"Missing {field} in {instance_key} for pole {pole_id}")

            for subform, subform_contents in section.get("subforms", {}).items():
                working_dict[instance_key].setdefault(subform, {})
                
                self.process_data(pole_id, subform, subform_contents, working_dict[instance_key][subform])

    
    def get_pole_data(self, pole_id):

        results = []

        working_dict = {}

        try:
            WebDriverWait(self.driver, 10).until(
                EC.text_to_be_present_in_element(
                    (By.CLASS_NAME, "c-CollectionEditTitle__Text"), pole_id
                )
            )
            print(f"Found pole: {pole_id}")
        except TimeoutException:
            print(f"Timeout waiting for pole: {pole_id}")
            self.missing_fields.setdefault(pole_id, [])
            return self.missing_fields[pole_id], working_dict


        for form_name, section in xpath_map.items():
            self.process_data(pole_id, form_name, section, working_dict)

        self.output_dict[pole_id] = working_dict

        if self.missing_fields[pole_id]:
            print(f"{pole_id}: Missing fields: {self.missing_fields[pole_id]}\n")
        else:
            print(f"{pole_id}: All fields found successfully!")

        for key, value in working_dict.items():
            print(f"{pole_id}: {key}: {value} \n")

        return self.missing_fields[pole_id], working_dict

    # Not yet functional
    def mid_span_correction(self, pole_id):

        try:
            WebDriverWait(self.driver, 10).until(
                EC.text_to_be_present_in_element(
                (By.CLASS_NAME, "c-CollectionEditTitle__Text"), 
                pole_id
                )
            )
        except TimeoutException:
            print(f"No pole info found (timeout)")

        try:
            mid_span_height = WebDriverWait(self.driver, 1).until(
            EC.presence_of_element_located((By.XPATH, xpath_map["communication_mid_span_height"]["xpath"]))
            )

            mid_span_clearance = WebDriverWait(self.driver, 1).until(
            EC.presence_of_element_located((By.XPATH, xpath_map["communication_ms_clearance"]["xpath"]))
            )

            if mid_span_clearance and not mid_span_height:
                mid_span_height.click()
                mid_span_height.send_keys(mid_span_clearance)
                self.actions.key_down(Keys.CONTROL).send_keys(
                    's').key_up(Keys.CONTROL).perform()
                self.actions.reset_actions()
        except:
            pass

        
    # Reel ID functions
    #---------------------------------------------------------------------------------------------------------------
    def create_reel_id_map(self, reel_id_file):

        with open(reel_id_file, newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            for row in reader:
                self.reel_id_map.setdefault(
                    row["Reel ID"], []).append(row["ID"])

    def insert_reel_id(self):

        for reel_id, poles in self.reel_id_map.items():


            pole_id_list = self.get_pole_id_list()
            not_found = []

            for pole in poles:
                if pole in pole_id_list:
                    WebDriverWait(self.driver, 10).until(EC.presence_of_element_located(
                        (By.XPATH, xpath_map["main"]["fields"]["reel_id"]["xpath"])))

                    WebDriverWait(self.driver, 10).until(EC.element_to_be_clickable(
                        (By.CLASS_NAME, "c-CollectionCard__link")))

                    self.get_next_pole(pole)

                    reel_id_page_element = self.driver.find_element(
                        By.XPATH, xpath_map["main"]["fields"]["reel_id"]["xpath"])

                    reel_id_page_element.click()

                    self.actions.key_down(Keys.CONTROL).send_keys('a').key_up(Keys.CONTROL).perform
                    self.actions.send_keys(Keys.DELETE)
                    self.actions.send_keys(reel_id)
                    self.actions.key_down(Keys.CONTROL).send_keys(
                        's').key_up(Keys.CONTROL).perform()
                    self.actions.reset_actions()

                    WebDriverWait(self.driver, 10).until(EC.presence_of_element_located(
                        (By.XPATH, xpath_map["main"]["fields"]["no_changes"]["xpath"])))
                    print("Found: " + pole)
                else:
                    not_found.append(pole)

            for pole in not_found:
                print("Not found: " + pole)
                
            
    # Final sag: D = (W * L^2) / (8 * H)
    # D = sag (ft)
    # W = unit weigth (lbs/ft)
    # L = span length (ft)
    # H = horizontal tension (lbs)
    #---------------------------------------------------------------------------------------------------------------
    def calculate_final_sag(self, pole_id, pole_dict):

        results = []
        span_count = 1

        for key, value in pole_dict.items():
            
            if key.startswith("span") and key != "span_type" and value.get("span_type") == "Fore Span": 

                span_type = value.get("span_type")
                comm_owner = value.get("communication_owner")

                span_length_ft = value.get("span_length_ft")
                span_length_in = value.get("span_length_in")

                if span_length_ft is None:
                    print(f"Inaccessible value: {pole_id} {key} \n")


                else:
                    try:
                        span_length = float(span_length_ft) + (float(span_length_in) / 12)
                    except (ValueError, TypeError):
                        self.inaccessible_span_lengths[pole_id] = key
                        print(f"{pole_id} {key}: could not parse span length as float, skipping \n")
                        continue

                    L = span_length
                    W = 0.09316
                    H = 7.795 * (L ** 0.8258)
                    D = (W * L ** 2) / (8 * H)

                    print(f"{pole_id} Comm {span_count}:\nL = {L}\nW = {W}\nH = {H}\nD = {D} \n")

                    results.append({
                        'pole_id': pole_id,
                        'span_type': span_type,
                        'comm_owner': comm_owner,
                        'span_length': L,
                        'horizontal_tension': H,
                        'assumed_weight': W,
                        'final_sag': D
                    })

                    span_count += 1

        if results:
            return results
        else:
            return {}

    def export_final_sag(self, job_name, output_path=None):

        output_path = f"{job_name}_final_sag.xlsx"

        output = []

        for pole_id, pole_dict in self.output_dict.items():

            final_sag_results = self.calculate_final_sag(pole_id, pole_dict)

            print(f"{final_sag_results} \n")

            for result in final_sag_results:

                print(f"{result} \n")
                
                output.append((
                    result['pole_id'],
                    result['span_type'],
                    result['comm_owner'],
                    result['span_length'],
                    result['horizontal_tension'],
                    result['assumed_weight'],
                    result['final_sag']
                ))

        df = pd.DataFrame(output, columns=["Pole ID", "Span Type", "Communication Owner", "Span Length", "Horizontal Tension", "Assumed Weight", "Final Sag (ft)"])
        df.to_excel(output_path, index=False)



    def export_missing_fields(self, job_name, output_path=None):

        output_path = f"{job_name}_missing_fields.xlsx"

        output = []

        for pole_id, missing_field_list in self.missing_fields.items():
            for field in missing_field_list:
                output.append((pole_id, field))

        df = pd.DataFrame(output, columns=["Pole ID", "Missing Field"])
        df.to_excel(output_path, index=False)




    # Debug

    def debug(self, xpath):
        elements = self.driver.find_elements(By.XPATH, xpath)
        print(len(elements))
        if elements:
            print(elements[0].get_attribute("outerHTML"))