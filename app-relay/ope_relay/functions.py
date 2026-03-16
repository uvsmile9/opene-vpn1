#
# OPENE TECHNOLOGIES CONFIDENTIAL
# _______________________________________
#
#  [2020] - [2021] Opene Technologies Incorporated
#  All Rights Reserved.
#
# NOTICE: All information contained herein is, and remains the property of Opene Technologies
# Incorporated and its suppliers, if any.  The intellectual and technical concepts contained herein
# are proprietary to Opene Technologies Incorporated and its suppliers and may be covered by
# U.S. and Foreign Patents, patents in process, and are protected by trade secret or copyright
# law. Dissemination of this information or reproduction of this material is strictly forbidden
# unless prior written permission is obtained from Opene Technologies Incorporated.
#

from hashlib import md5


def convert_dict2str(data: dict):
    if not isinstance(data, dict):
        raise Exception("unexcepted data, except dict, accept {}".format(
            type(data)))
    keys = sorted(data.keys())
    data_str = "&".join("{}={}".format(k, data[k]) for k in keys)
    return data_str


def convert_md5(s: str):
    return md5(s.encode()).hexdigest()
